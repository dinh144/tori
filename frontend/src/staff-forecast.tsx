import { useState } from "react";
import type { Locale } from "./api";
import { DemoLabel } from "./demo-label";
import { LoadStatus } from "./staff-desk-controls";
import { useAdminData } from "./staff-request";
import { Nothing } from "./states";
import { ViewTabs } from "./view-tabs";

type Check = { periods: number; sold: number; forecast_error: number; last_month_error: number; inside: number };
type Kind = "bike" | "accessory" | "helmet" | "part" | "tool" | "wear" | "electronics";
type Group = { kind: Kind; weeks: number; recent_units: number; last_month: number; estimate: { expected: number; low: number; high: number; last_month: number } | null; check: Check };
type Forecast = { first_day: string; last_day: string; weeks: number; demo: boolean; groups: Group[]; check: Check };

/** What each group is expected to sell in the next four weeks, next to how wrong the same rule was before. */
export function StaffForecast({ locale, kinds }: { locale: Locale; kinds: Record<Kind, string[]> }) {
  const vi = locale === "vi";
  const { data, error } = useAdminData<Forecast>("/admin/demand-forecast");
  const date = (value: string) => new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeZone: "Asia/Ho_Chi_Minh" }).format(new Date(value));
  const number = (value: number) => new Intl.NumberFormat(locale, { maximumFractionDigits: 1 }).format(value);
  return <><h1>{vi ? "Dự báo bán hàng" : "Sales forecast"}</h1>
    {data?.demo && <DemoLabel locale={locale} />}
    {!data ? <LoadStatus locale={locale} error={error} />
      : !data.groups.length ? <Nothing next={vi ? "Dự báo dùng dữ liệu đến hết hôm qua và cần ít nhất 8 tuần." : "The forecast uses sales through yesterday and needs at least 8 weeks."}>{vi ? "Chưa có dữ liệu bán hàng cho kỳ dự báo." : "No sales data for the forecast period."}</Nothing>
      : <>
        <p>{vi ? `Số sản phẩm mỗi nhóm có thể bán từ ${date(data.first_day)} đến ${date(data.last_day)}.` : `Items each group may sell from ${date(data.first_day)} to ${date(data.last_day)}.`}
          {vi ? ` Cách tính: trung bình mỗi tuần của 8 tuần gần nhất, nhân 4. Dựa trên ${data.weeks} tuần đơn hàng, không tính hàng đã hủy.`
            : ` The rule: the weekly average of the last 8 weeks, times 4. Based on ${data.weeks} ${data.weeks === 1 ? "week" : "weeks"} of orders, without cancelled items.`}</p>
        {data.groups.some(({ estimate }) => estimate) && <p>{vi ? "Đây là ước tính. Số nhỏ là khoảng dự báo: khoảng 8 trên 10 lần, số bán thật nằm trong đó."
          : "This is an estimate. The small numbers are its range: about 8 times in 10 the real number falls inside."}</p>}
        <table className="admin-panel forecast">
          <thead><tr>
            <th scope="col">{vi ? "Nhóm" : "Group"}</th>
            <th scope="col">{vi ? "4 tuần tới" : "Next 4 weeks"}</th>
            <th scope="col">{vi ? "4 tuần qua" : "Last 4 weeks"}</th>
            <th scope="col">{vi ? "Từng lệch" : "Past error"}</th>
          </tr></thead>
          <tbody>{data.groups.map(({ kind, weeks, estimate, check, recent_units, last_month }) => <tr key={kind}>
            <th scope="row">{kinds[kind][vi ? 0 : 1]}</th>
            <td>{estimate ? <><strong>{number(estimate.expected)}</strong> <small>{number(estimate.low)}–{number(estimate.high)}</small></>
              : <small>{weeks < 8 ? vi ? `Chưa đủ dữ liệu: mới có ${weeks} tuần` : `Not enough data: only ${weeks} ${weeks === 1 ? "week" : "weeks"}`
                : vi ? `Chưa đủ dữ liệu: ${recent_units} sản phẩm trong 8 tuần qua` : `Not enough data: ${recent_units} items in the last 8 weeks`}</small>}</td>
            <td>{number(last_month)}</td>
            <td>{check.periods ? <>{number(check.forecast_error)} <small>{vi ? "như tháng trước" : "same as last month"}: {number(check.last_month_error)}</small></> : "—"}</td>
          </tr>)}</tbody>
        </table>
        <section>
          <h2>{vi ? "Dự báo này đúng đến đâu?" : "How good is this forecast?"}</h2>
          {data.check.periods ? <p>{vi
            ? `Cách tính này được thử lại trên những tuần cũ mà nó chưa thấy: lệch trung bình ${number(data.check.forecast_error)} sản phẩm mỗi nhóm; cách “như tháng trước” lệch ${number(data.check.last_month_error)}. Trung bình mỗi nhóm bán ${number(data.check.sold)} sản phẩm trong 4 tuần. Số bán thật nằm trong khoảng dự báo ${data.check.inside} trên ${data.check.periods} lần (các giai đoạn thử có tuần trùng nhau).`
            : `We tried the rule on past weeks it had not seen: it was off by ${number(data.check.forecast_error)} items per group on average; “same as last month” was off by ${number(data.check.last_month_error)}. A group sold ${number(data.check.sold)} items in 4 weeks on average. The real number was inside the range ${data.check.inside} of ${data.check.periods} times (the test periods share some weeks).`}
            {" "}{data.check.forecast_error < data.check.last_month_error ? vi ? "Dự báo sát hơn con số tháng trước." : "The forecast was closer than last month’s number."
              : vi ? "Dự báo không sát hơn con số tháng trước." : "The forecast was no closer than last month’s number."}</p>
            : <p>{vi ? "Chưa đủ tuần cũ để thử lại cách tính này." : "There are not enough past weeks to test the rule yet."}</p>}
          {data.demo && <p>{vi ? "Các đơn hàng này là mô phỏng. Kết quả chỉ cho thấy cách tính chạy ra sao, không cho biết cửa hàng thật sẽ bán được bao nhiêu."
            : "These orders are simulated. The result shows how the rule works, not what a real shop would sell."}</p>}
        </section>
      </>}
    <SearchMisses locale={locale} />
  </>;
}

type Miss = { words: string; times: number; last: string };

/** What to stock, or which name to add: the words that customers searched and found nothing for. */
function SearchMisses({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const [days, setDays] = useState<"30" | "90">("30");
  const { data, error } = useAdminData<Miss[]>(`/admin/search-misses?days=${days}`);
  const date = new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeZone: "Asia/Ho_Chi_Minh" });
  return <section className="mt-6" aria-labelledby="misses-heading">
    <h2 id="misses-heading">{vi ? "Khách tìm mà không có" : "Searched for, not found"}</h2>
    <p>{vi ? "Những từ khách tìm từ 2 lần trở lên mà cửa hàng chưa có kết quả nào. Khi từ đó tìm ra sản phẩm, nó rời danh sách."
      : "Words searched at least twice that find no product. A phrase leaves the list once the words find something."}</p>
    <ViewTabs label={vi ? "Thời gian" : "Period"} value={days} choose={setDays} views={[["30", vi ? "30 ngày" : "30 days"], ["90", vi ? "90 ngày" : "90 days"]]}>
      {!data ? <LoadStatus locale={locale} error={error} />
        : !data.length ? <Nothing>{vi ? "Chưa có gì trong thời gian này." : "Nothing in this period."}</Nothing>
        : <table className="admin-panel forecast misses">
          <thead><tr>
            <th scope="col">{vi ? "Khách tìm" : "Searched for"}</th>
            <th scope="col">{vi ? "Số lần" : "Times"}</th>
            <th scope="col">{vi ? "Gần nhất" : "Last"}</th>
          </tr></thead>
          <tbody>{data.map(({ words, times, last }) => <tr key={words}>
            <th scope="row">{words}</th>
            <td>{new Intl.NumberFormat(locale).format(times)}</td>
            <td>{date.format(new Date(last))}</td>
          </tr>)}</tbody>
        </table>}
    </ViewTabs>
  </section>;
}
