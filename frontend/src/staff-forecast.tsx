import { useState } from "react";
import type { Locale } from "./api";
import { Button } from "./components/ui/button";
import { RecordCell, RecordList, TableBody, TableHead, TableHeader, TableRow } from "./components/ui/table";
import { DemoLabel } from "./demo-label";
import { useAdminData } from "./staff-request";
import { ErrorState, Nothing, PageHeader, Rows } from "./states";
import { ViewTabs } from "./view-tabs";
import "./staff-forecast.css";

type Check = { periods: number; sold: number; forecast_error: number; last_month_error: number; inside: number };
type Kind = "bike" | "accessory" | "helmet" | "part" | "tool" | "wear" | "electronics";
type Group = { kind: Kind; weeks: number; recent_units: number; last_month: number; estimate: { expected: number; low: number; high: number; last_month: number } | null; check: Check };
type Forecast = { first_day: string; last_day: string; weeks: number; demo: boolean; groups: Group[]; check: Check };

const localDate = (locale: Locale) => new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeZone: "Asia/Ho_Chi_Minh" });
const localNumber = (locale: Locale) => new Intl.NumberFormat(locale, { maximumFractionDigits: 1 });

function ReadFailure({ locale, title, retry }: { locale: Locale; title: string; retry: () => void }) {
  return <ErrorState title={title}
    action={<Button variant="outline" onClick={retry}>{locale === "vi" ? "Thử lại" : "Retry"}</Button>} />;
}

function Pending({ children }: { children: string }) {
  return <><p role="status">{children}</p><Rows count={2} /></>;
}

export function StaffForecast({ locale, kinds }: { locale: Locale; kinds: Record<Kind, string[]> }) {
  const vi = locale === "vi";
  const [version, setVersion] = useState(0);
  const { data, error, refreshing } = useAdminData<Forecast>(`/admin/demand-forecast${version ? `?v=${version}` : ""}`);
  const date = localDate(locale);
  const estimated = data?.groups.filter(({ estimate }) => estimate);
  const insufficient = data?.groups.filter(({ estimate }) => !estimate);

  return <div className="forecast-page">
    <PageHeader title={vi ? "Dự báo bán hàng" : "Sales forecast"} />
    {error && !refreshing
      ? <ReadFailure locale={locale} title={vi ? "Không tải được dự báo" : "Couldn’t load forecast"} retry={() => setVersion((v) => v + 1)} />
      : !data ? <Pending>{vi ? "Đang tải dự báo…" : "Loading forecast…"}</Pending>
        : <>
          <div className="forecast-scope">
            {data.demo && <DemoLabel locale={locale} />}
            <p><strong>{vi ? "4 tuần tới" : "Next 4 weeks"}</strong>{" · "}
              <time dateTime={data.first_day}>{date.format(new Date(data.first_day))}</time>
              {" – "}
              <time dateTime={data.last_day}>{date.format(new Date(data.last_day))}</time>
            </p>
            <p>{vi ? "Đơn vị: sản phẩm" : "Units: items"}</p>
            {data.demo && <p>{vi ? "Các đơn hàng này là mô phỏng. Kết quả chỉ minh họa cách tính."
              : "These orders are simulated. The results illustrate the method."}</p>}
          </div>

          <div className="forecast-results">
            <section aria-labelledby="forecast-estimates">
              <h2 id="forecast-estimates">{vi ? "Ước tính" : "Estimates"}</h2>
              {estimated?.length ? <GroupRecords locale={locale} kinds={kinds} groups={estimated} estimated />
                : <Nothing next={vi ? "Dự báo dùng dữ liệu đến hết hôm qua và cần ít nhất 8 tuần."
                  : "The forecast uses sales through yesterday and needs at least 8 weeks."}>
                  {vi ? "Chưa đủ dữ liệu để dự báo" : "Not enough data to forecast"}
                </Nothing>}
            </section>
            <Accuracy locale={locale} data={data} />
          </div>

          {!!insufficient?.length && <section aria-labelledby="forecast-insufficient">
            <h2 id="forecast-insufficient">{vi ? "Chưa đủ dữ liệu" : "Insufficient data"}</h2>
            <GroupRecords locale={locale} kinds={kinds} groups={insufficient} estimated={false} />
          </section>}
        </>}
    <SearchMisses locale={locale} />
  </div>;
}

function GroupRecords({ groups, kinds, locale, estimated }: {
  groups: Group[]; kinds: Record<Kind, string[]>; locale: Locale; estimated: boolean;
}) {
  const vi = locale === "vi";
  const number = localNumber(locale);
  const expected = vi ? "Dự kiến" : "Expected";
  const interval = vi ? "Khoảng dự báo" : "Forecast range";
  const basis = vi ? "Lịch sử" : "History";
  const previous = vi ? "Đã bán · 4 tuần" : "Sold · last 4 weeks";
  const error = vi ? "Từng lệch" : "Past error";
  const showError = estimated || groups.some(({ check }) => check.periods > 0);
  return <RecordList className="forecast-records" aria-labelledby={estimated ? "forecast-estimates" : "forecast-insufficient"}>
    <TableHeader role="rowgroup"><TableRow role="row">
      <TableHead role="columnheader">{vi ? "Nhóm" : "Group"}</TableHead>
      {estimated ? <>
        <TableHead role="columnheader" className="forecast-number">{expected}</TableHead>
        <TableHead role="columnheader" className="forecast-number">{interval}</TableHead>
      </> : <TableHead role="columnheader">{basis}</TableHead>}
      <TableHead role="columnheader" className="forecast-number">{previous}</TableHead>
      {showError && <TableHead role="columnheader" className="forecast-number">{error}</TableHead>}
    </TableRow></TableHeader>
    <TableBody role="rowgroup">
      {groups.map(({ kind, weeks, estimate, check, recent_units, last_month }) => <TableRow role="row" key={kind}>
        <TableHead role="rowheader" scope="row">{kinds[kind][vi ? 0 : 1]}</TableHead>
        {estimate ? <>
          <RecordCell className="forecast-number" label={expected}><strong>{number.format(estimate.expected)}</strong></RecordCell>
          <RecordCell className="forecast-number" label={interval}><span>{number.format(estimate.low)}–{number.format(estimate.high)}</span></RecordCell>
        </> : <RecordCell label={basis}><span>{weeks < 8
          ? vi ? `${number.format(weeks)} tuần có dữ liệu` : `${number.format(weeks)} ${weeks === 1 ? "week" : "weeks"} of history`
          : vi ? `${number.format(recent_units)} sản phẩm trong 8 tuần qua`
            : `${number.format(recent_units)} ${recent_units === 1 ? "item" : "items"} in the last 8 weeks`}</span></RecordCell>}
        <RecordCell className="forecast-number" label={previous}><span>{number.format(last_month)}</span></RecordCell>
        {showError && <RecordCell className="forecast-number" label={error}><span>{check.periods ? <>
          {number.format(check.forecast_error)}
          <small>{vi ? "Như tháng trước" : "Same as last month"}{" · "}{number.format(check.last_month_error)}</small>
        </> : "—"}</span></RecordCell>}
      </TableRow>)}
    </TableBody>
  </RecordList>;
}

function Accuracy({ locale, data }: { locale: Locale; data: Forecast }) {
  const vi = locale === "vi";
  const number = localNumber(locale);
  const check = data.check;
  return <details className="forecast-accuracy">
    <summary>{vi ? "Xem độ chính xác" : "Check accuracy"}</summary>
    <div>
      {check.periods ? <>
        <p>{vi
          ? "Dự báo được thử trên những tuần cũ chưa dùng để tính. Các kỳ thử có tuần trùng nhau."
          : "The forecast was tested on past weeks held back from the calculation. Test periods overlap."}</p>
        <dl>
          <dt>{vi ? "Sai số dự báo" : "Forecast error"}</dt><dd>{number.format(check.forecast_error)}</dd>
          <dt>{vi ? "Sai số nếu lấy số tháng trước" : "Error using last month’s sales"}</dt><dd>{number.format(check.last_month_error)}</dd>
          <dt>{vi ? "Bán trung bình mỗi nhóm trong 4 tuần" : "Average sold per group in 4 weeks"}</dt><dd>{number.format(check.sold)}</dd>
          <dt>{vi ? "Số bán nằm trong khoảng" : "Sales within the forecast range"}</dt>
          <dd>{vi ? `${number.format(check.inside)} trên ${number.format(check.periods)} lần`
            : `${number.format(check.inside)} of ${number.format(check.periods)} times`}</dd>
        </dl>
        <p>{check.forecast_error < check.last_month_error ? vi ? "Dự báo sát hơn con số tháng trước." : "The forecast was closer than last month’s number."
          : vi ? "Dự báo không sát hơn con số tháng trước." : "The forecast was no closer than last month’s number."}</p>
      </> : <p>{vi ? "Chưa đủ tuần cũ để thử lại cách tính này." : "There are not enough past weeks to test the rule yet."}</p>}
      <p>{vi
        ? `Lấy số bán trung bình mỗi tuần của 8 tuần gần nhất rồi nhân 4. Mỗi nhóm cần ít nhất 8 sản phẩm bán ra trong 8 tuần đó. Dữ liệu có ${number.format(data.weeks)} tuần đơn hàng, tính đến hết hôm qua và bỏ hàng đã hủy.`
        : `The weekly average from the last 8 weeks is multiplied by 4. Each group needs at least 8 items sold in those 8 weeks. There are ${number.format(data.weeks)} ${data.weeks === 1 ? "week" : "weeks"} of orders through yesterday, excluding cancelled items.`}</p>
      {data.groups.some(({ estimate }) => estimate) && <p>{vi ? "Khoảng dự báo được tính để bao quát khoảng 8 trên 10 kết quả."
        : "The forecast range aims to cover about 8 in 10 outcomes."}</p>}
    </div>
  </details>;
}

type Miss = { words: string; times: number; last: string };

function SearchMisses({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const [days, setDays] = useState<"30" | "90">("30");
  const [version, setVersion] = useState(0);
  const { data, error, refreshing } = useAdminData<Miss[]>(`/admin/search-misses?days=${days}${version ? `&v=${version}` : ""}`);
  const date = localDate(locale);
  const number = localNumber(locale);
  const timesLabel = vi ? "Số lần" : "Times";
  const lastLabel = vi ? "Gần nhất" : "Last";
  return <section aria-labelledby="misses-heading">
    <h2 id="misses-heading">{vi ? "Khách tìm mà không có" : "Searched for, not found"}</h2>
    <p>{vi ? "Từ khóa được tìm ít nhất 2 lần và vẫn chưa có sản phẩm phù hợp."
      : "Search terms used at least twice that still return no products."}</p>
    <ViewTabs label={vi ? "Thời gian" : "Period"} value={days} choose={setDays} views={[["30", vi ? "30 ngày" : "30 days"], ["90", vi ? "90 ngày" : "90 days"]]}>
      {error && !refreshing
        ? <ReadFailure locale={locale} title={vi ? "Không tải được lượt tìm kiếm" : "Couldn’t load searches"} retry={() => setVersion((v) => v + 1)} />
        : !data ? <Pending>{vi ? "Đang tải lượt tìm kiếm…" : "Loading searches…"}</Pending>
          : !data.length ? <Nothing>{vi ? "Chưa có gì trong thời gian này." : "Nothing in this period."}</Nothing>
            : <RecordList className="forecast-records" aria-labelledby="misses-heading">
              <TableHeader role="rowgroup"><TableRow role="row">
                <TableHead role="columnheader">{vi ? "Khách tìm" : "Searched for"}</TableHead>
                <TableHead role="columnheader" className="forecast-number">{timesLabel}</TableHead>
                <TableHead role="columnheader" className="forecast-number">{lastLabel}</TableHead>
              </TableRow></TableHeader>
              <TableBody role="rowgroup">{data.map(({ words, times, last }) => <TableRow role="row" key={words}>
                <TableHead role="rowheader" scope="row">{words}</TableHead>
                <RecordCell className="forecast-number" label={timesLabel}><span>{number.format(times)}</span></RecordCell>
                <RecordCell className="forecast-number" label={lastLabel}><time dateTime={last}>{date.format(new Date(last))}</time></RecordCell>
              </TableRow>)}</TableBody>
            </RecordList>}
    </ViewTabs>
  </section>;
}
