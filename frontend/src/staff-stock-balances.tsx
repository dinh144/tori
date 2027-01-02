import { useSearchParams } from "react-router";
import { useState } from "react";
import type { ReactNode } from "react";
import type { Locale } from "./api";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { NativeSelect } from "./components/ui/native-select";
import { RecordCell, RecordList, TableBody, TableHead, TableHeader, TableRow } from "./components/ui/table";
import { PageButtons } from "./staff-desk-controls";
import { useAdminData } from "./staff-request";
import { ErrorState, Nothing, Rows } from "./states";
import { optionText } from "./variant-choices";
import "./staff-stock.css";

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

export function StaffStockBalances({ locale, store, version, busy, activeSku, panelOpen, showLots, storeSelect, children }: {
  locale: Locale; store: number; version: number; busy: boolean; activeSku?: string; panelOpen: boolean;
  showLots: (sku: string, trigger: HTMLElement) => void; storeSelect: ReactNode; children?: ReactNode;
}) {
  const vi = locale === "vi";
  const language = vi ? 0 : 1;
  const [paramsFromPage] = useSearchParams();
  const [level, setLevel] = useState(() => Object.keys(labels).find((name) => name === paramsFromPage.get("level")) ?? "");
  const [offset, setOffset] = useState(0);
  const [term, setTerm] = useState("");
  const [retry, setRetry] = useState(0);
  const params = new URLSearchParams({ locale, offset: String(offset) });
  if (level) params.set("level", level);
  if (term.trim()) params.set("term", term.trim());
  params.set("v", String(version + retry));
  const { data, error } = useAdminData<Balances>(`/admin/stock-balances/${store}?${params}`);
  const itemLabel = vi ? "Mặt hàng" : "Item";
  const countLabel = vi ? "Có thể bán" : "Sellable";
  const levelLabel = vi ? "Mức tồn kho" : "Stock level";
  const viewLabel = vi ? "Xem lô" : "View lots";

  return <div className="stock-workspace" data-panel={panelOpen}>
    <div className="stock-toolbar">
      <fieldset disabled={busy}>{storeSelect}</fieldset>
      <form className="stock-search stock-list-part" role="search" onSubmit={(event) => {
        event.preventDefault();
        if (term.trim()) showLots(term.trim(), event.currentTarget.querySelector("input")!);
      }}>
        <label>{vi ? "Tìm theo tên hoặc mã hàng" : "Find by name or SKU"}<Input type="search" value={term} maxLength={200}
          onChange={(event) => { setTerm(event.target.value); setOffset(0); }} /></label>
        <Button type="submit" variant="outline" disabled={!term.trim() || busy}>{vi ? "Tra lô theo SKU" : "Find lots by SKU"}</Button>
      </form>
      <label className="stock-list-part">{levelLabel}<NativeSelect value={level} onChange={(event) => { setLevel(event.target.value); setOffset(0); }}>
        <option value="">{vi ? "Tất cả mức tồn kho" : "All stock levels"}</option>
        {Object.entries(labels).map(([value, label]) => <option key={value} value={value}>{label[language]}</option>)}
      </NativeSelect></label>
      {data && <p className="stock-list-part stock-threshold">{vi ? "Ngưỡng tồn kho thấp" : "Low-stock threshold"}: {data.low_threshold || (vi ? "Tắt" : "Off")}</p>}
    </div>
    <div className="stock-panes">
      <section className="stock-list-part stock-balances" aria-labelledby="stock-balances-title">
        <h2 id="stock-balances-title">{vi ? "Tồn kho có thể bán" : "Sellable stock"}</h2>
        {error ? <ErrorState title={vi ? "Không tải được tồn kho" : "Could not load inventory"} action={
          <Button variant="outline" onClick={() => setRetry((value) => value + 1)}>{vi ? "Thử lại" : "Retry"}</Button>
        } /> : !data ? <>
          <p role="status">{vi ? "Đang tải tồn kho…" : "Loading inventory…"}</p><Rows count={4} />
        </> : data.items.length === 0 ? <Nothing>{vi ? "Không tìm thấy mặt hàng" : "No matching items"}</Nothing> :
          <RecordList className="stock-records" aria-labelledby="stock-balances-title">
            <TableHeader role="rowgroup"><TableRow role="row">
              <TableHead role="columnheader">{itemLabel}</TableHead>
              <TableHead role="columnheader" className="stock-count">{countLabel}</TableHead>
              <TableHead role="columnheader">{levelLabel}</TableHead>
              <TableHead role="columnheader"><span className="sr-only">{vi ? "Lô hàng" : "Lots"}</span></TableHead>
            </TableRow></TableHeader>
            <TableBody role="rowgroup">{data.items.map((item) => <TableRow role="row" key={item.sku} data-selected={activeSku === item.sku}>
              <RecordCell label={itemLabel} className="stock-item"><span>{goodsText(item, locale) && <strong>{goodsText(item, locale)}</strong>}{item.sku}</span></RecordCell>
              <RecordCell label={countLabel} className="stock-count"><span>{item.sellable ?? "—"}</span></RecordCell>
              <RecordCell label={levelLabel}><span>{labels[item.level][language]}</span></RecordCell>
              <RecordCell label="" className="stock-view">
                <Button variant="outline" disabled={busy} onClick={(event) => showLots(item.sku, event.currentTarget)}>
                  {viewLabel}<span className="sr-only"> {item.sku}</span>
                </Button>
              </RecordCell>
            </TableRow>)}</TableBody>
          </RecordList>}
        {data && (offset > 0 || data.items.length === 50) && <PageButtons locale={locale} offset={offset} go={setOffset} size={50} more={data.items.length === 50} />}
      </section>
      {children}
    </div>
  </div>;
}
