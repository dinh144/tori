import { useSearchParams } from "react-router";
import { useState } from "react";
import type { Locale } from "./api";
import { Button } from "./components/ui/button";
import { NativeSelect } from "./components/ui/native-select";
import { LoadStatus, PageButtons } from "./staff-desk-controls";
import { useAdminData } from "./staff-request";
import { Nothing, Rows } from "./states";
import { optionText } from "./variant-choices";

const labels = {
  zero: ["Hết hàng có thể bán", "Zero sellable stock"],
  low: ["Sắp hết hàng", "Low stock"],
  unrecorded: ["Chưa ghi nhận", "Unrecorded"],
  available: ["Còn hàng", "In stock"],
};
type Level = keyof typeof labels;
type Balances = { low_threshold: number; items: { sku: string; level: Level; sellable: number | null; name?: string | null; options?: Record<string, string> }[] };

/** What a stock row is, in words: "Fizik Kudo MIPS · Cỡ M, White". */
export const goodsText = (item: { name?: string | null; options?: Record<string, string> }, locale: Locale) =>
  [item.name, optionText(item.options ?? {}, locale)].filter(Boolean).join(" · ");

/** `quiet`: another list on the page already says that it loads. */
export function StaffStockBalances({ locale, store, version, quiet, showLots }: { locale: Locale; store: number; version: number; quiet: boolean; showLots: (sku: string) => void }) {
  const vi = locale === "vi";
  const language = vi ? 0 : 1;
  const [paramsFromPage] = useSearchParams();
  const [level, setLevel] = useState(() => Object.keys(labels).find((name) => name === paramsFromPage.get("level")) ?? "");
  const [offset, setOffset] = useState(0);
  const [term, setTerm] = useState("");
  const params = new URLSearchParams({ locale, offset: String(offset) });
  if (level) params.set("level", level);
  if (term.trim()) params.set("term", term.trim());
  params.set("v", String(version));
  const { data, error } = useAdminData<Balances>(`/admin/stock-balances/${store}?${params}`);

  return <section className="admin-panel">
    <h2>{vi ? "Tồn kho có thể bán" : "Sellable stock"}</h2>
    <div className="staff-actions">
      <label>{vi ? "Tìm theo tên hoặc mã hàng" : "Find by name or SKU"}<input type="search" value={term} maxLength={200} onChange={(event) => { setTerm(event.target.value); setOffset(0); }} /></label>
      <label>{vi ? "Mức tồn kho" : "Stock level"}<NativeSelect value={level} onChange={(event) => { setLevel(event.target.value); setOffset(0); }}>
        <option value="">{vi ? "Tất cả mức tồn kho" : "All stock levels"}</option>
        {Object.entries(labels).map(([value, label]) => <option key={value} value={value}>{label[language]}</option>)}
      </NativeSelect></label>
      {data && <span>{vi ? "Ngưỡng tồn kho thấp" : "Low-stock threshold"}: {data.low_threshold || (vi ? "Tắt" : "Off")}</span>}
    </div>
    {!data ? quiet && !error ? <Rows count={4} /> : <LoadStatus locale={locale} error={error} /> : data.items.length === 0 ? <Nothing>{vi ? "Không tìm thấy hàng phù hợp." : "No matching stock."}</Nothing> :
      <ul className="desk-stock-balances" role="list">{data.items.map((item) => <li key={item.sku} className="staff-actions">
        <div className="grid min-w-0 flex-1 basis-64 wrap-anywhere"><strong>{goodsText(item, locale)}</strong><small>{item.sku}</small></div><span>{labels[item.level][language]}{item.sellable === null ? "" : ` · ${item.sellable}`}</span>
        <Button size="sm" variant="outline" onClick={() => showLots(item.sku)}>{vi ? "Xem lô" : "View lots"}<span className="sr-only"> {item.sku}</span></Button>
      </li>)}</ul>}
    <PageButtons locale={locale} offset={offset} go={setOffset} size={50} more={data?.items.length === 50} />
  </section>;
}
