import { Bar, BarChart, CartesianGrid, XAxis, YAxis } from "recharts";
import type { Locale } from "./api";
import { ChartContainer, ChartLegend, ChartLegendContent, ChartTooltip, ChartTooltipContent } from "./components/ui/chart";

// Recharts measures each label in the element with this id. It swaps the text node every time, and with the :has() rules
// of our styles each new node restyles the whole page: the screen stood still for half a second, or seconds on a slow
// computer. This element keeps one node and only changes its text.
if (!document.getElementById("recharts_measurement_span")) {
  const text = new Text("0");
  const span = document.createElement("span");
  span.id = "recharts_measurement_span";
  span.ariaHidden = "true";
  span.style.cssText = "position: absolute; top: -20000px";
  span.append(text);
  Object.defineProperty(span, "textContent", { get: () => text.data, set: (value: string) => { text.data = value; } });
  document.body.append(span);
}

type Point = { key: string; name: string; captured_sales_minor: number; settled_sale_refunds_minor: number };

/** A bar for the money taken; its refunds are in the tooltip, which the arrow keys open as well. The table on the page holds the same numbers. */
export function RevenueChart({ locale, currency, money, points }: { locale: Locale; currency: string; money: (minor: number) => string; points: Point[] }) {
  const vi = locale === "vi";
  const taken = vi ? "Đã thu" : "Taken";
  const short = new Intl.NumberFormat(locale, { notation: "compact", maximumFractionDigits: 1 });
  const tick = { fill: "var(--muted)" };
  return <ChartContainer config={{ captured_sales_minor: { label: taken, color: "var(--inverse)" } }} className="revenue-chart">
    <BarChart data={points} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}
      aria-label={vi ? "Biểu đồ tiền đã thu. Dùng phím mũi tên để xem từng cột và tiền đã hoàn; bảng bên dưới có cùng số liệu." : "Chart of money taken. Use the arrow keys to read each bar and its refunds; the table below holds the same numbers."}>
      <CartesianGrid vertical={false} />
      <XAxis dataKey="name" tick={tick} tickLine={false} axisLine={false} tickMargin={8} minTickGap={16} tickFormatter={(name: string) => name.split(" – ")[0]} />
      <YAxis width="auto" tick={tick} tickLine={false} axisLine={false} tickFormatter={(minor: number) => short.format(minor / (currency === "VND" ? 1 : 100))} />
      {/* The live region tells a screen reader the bar that the arrow keys reach. */}
      <ChartTooltip isAnimationActive={false} content={({ active, payload }) => <div role="status"><ChartTooltipContent active={active} payload={payload} className="revenue-tip" formatter={(_, __, ___, ____, point) => <div>
        <span>{taken}<b>{money((point as unknown as Point).captured_sales_minor)}</b></span>
        <span>{vi ? "Đã hoàn" : "Refunded"}<b>{money((point as unknown as Point).settled_sale_refunds_minor)}</b></span>
      </div>} labelFormatter={(_, payload) => payload[0]?.payload.name} /></div>} />
      <ChartLegend verticalAlign="top" itemSorter={null} content={<ChartLegendContent />} />
      <Bar dataKey="captured_sales_minor" fill="var(--inverse)" maxBarSize={40} isAnimationActive={false} minPointSize={(taken) => taken ? 3 : 0} />
    </BarChart>
  </ChartContainer>;
}
