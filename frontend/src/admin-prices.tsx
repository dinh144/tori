import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link } from "react-router";
import { formatPrice, type Locale } from "./api";
import { Badge } from "./components/ui/badge";
import { Button } from "./components/ui/button";
import { Combobox, ComboboxContent, ComboboxEmpty, ComboboxInput, ComboboxItem, ComboboxList } from "./components/ui/combobox";
import { Input } from "./components/ui/input";
import { ConfirmButton } from "./confirm-button";
import { priceIn, PriceInput } from "./price-input";
import { request, RequestError, useAdminData } from "./staff-request";
import { saved } from "./staff-saved";
import { ErrorState, Loading, Nothing, PageHeader, WaitButton } from "./states";
import { optionText } from "./variant-choices";
import "./admin-prices.css";

type Good = { slug: string; name: string };
type Limits = { max_percent: number; lowest_vnd: number; left_out: string[]; revision: number };
type Range = [low: number, high: number];
type Outlook = { units: Range; revenue_vnd: Range };
type Line = { sku: string; options: Record<string, string>; stock: number; sold: number; age_days: number | null; regular_vnd: number; price_vnd: number; new_vnd: number | null };
type Suggestion = Good & {
  percent: number; age_days: number; age_exact: boolean; stock: number; sold: number; demo: boolean;
  thin: ("few_sales" | "undated_stock" | "short_history")[]; kept: Outlook; lowered: Outlook; lines: Line[]; code_below_floor: boolean; fingerprint: string;
};
type Applied = Good & { id: number; lines: { sku: string; options: Record<string, string>; old_vnd: number; price_vnd: number }[] };
type Page = { limits: Limits | null; suggestions: Suggestion[]; applied: Applied[]; unknown_age: Good[]; goods: Good[] };

const thinReasons = {
  few_sales: ["bán dưới 5 chiếc trong 90 ngày", "fewer than 5 sold in 90 days"],
  undated_stock: ["một phần hàng không có ngày nhập", "some stock has no arrival date"],
  short_history: ["hàng về chưa đủ 90 ngày", "the stock came less than 90 days ago"],
} as const;


function LimitsForm({ locale, page, busy, error, onSave }: { locale: Locale; page: Page; busy: boolean; error: string; onSave: (limits: Limits) => void }) {
  const vi = locale === "vi";
  const { limits, goods } = page;
  const [leftOut, setLeftOut] = useState(limits?.left_out ?? []);
  const label = vi ? "Hàng không gợi ý" : "Goods left out";

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    onSave({ max_percent: Number(form.get("max_percent")), lowest_vnd: priceIn(form, "lowest_vnd"), left_out: leftOut, revision: limits?.revision ?? 0 });
  }

  // The owner's values fill the form; without a saved version nothing is suggested.
  return <form className="admin-panel prices-limits" onSubmit={submit}>
    <h2>{vi ? "Giới hạn" : "Limits"}</h2>
      <label>{vi ? "Giảm nhiều nhất (%)" : "Largest discount (%)"}<Input name="max_percent" type="number" min="1" max="90" required defaultValue={limits?.max_percent ?? 20} /></label>
      <label>{vi ? "Giá thấp nhất (đồng)" : "Lowest price (VND)"}<PriceInput name="lowest_vnd" value={limits?.lowest_vnd ?? 50_000} max={1_000_000_000_000} locale={locale} /></label>
      <label>{label}<Combobox items={goods.filter(({ slug }) => !leftOut.includes(slug))} itemToStringLabel={({ name }: Good) => name} value={null} autoHighlight
        onValueChange={(good: Good | null) => { if (good) setLeftOut([...leftOut, good.slug]); }}>
        <ComboboxInput placeholder={vi ? "Tìm theo tên" : "Search by name"} />
        <ComboboxContent>
          <ComboboxEmpty>{vi ? "Không tìm thấy sản phẩm." : "No products found."}</ComboboxEmpty>
          <ComboboxList>{(good: Good) => <ComboboxItem key={good.slug} value={good} className="min-h-11 text-base">{good.name}</ComboboxItem>}</ComboboxList>
        </ComboboxContent>
      </Combobox></label>
    {leftOut.length > 0 && <ul aria-label={label} className="flex list-none flex-wrap gap-2 p-0">{leftOut.map((slug) => {
      const name = goods.find((good) => good.slug === slug)?.name ?? slug;
      return <li key={slug}><Button type="button" variant="outline" aria-label={vi ? `Bỏ ${name} khỏi danh sách` : `Remove ${name} from the list`}
        onClick={() => setLeftOut(leftOut.filter((item) => item !== slug))}>{name} <span aria-hidden="true">×</span></Button></li>;
    })}</ul>}
    <WaitButton type="submit" busy={busy} error={error}>{limits ? vi ? "Lưu giới hạn" : "Save limits" : vi ? "Bật gợi ý giá" : "Turn on suggestions"}</WaitButton>
  </form>;
}

function Card({ locale, row, busy, refused, onAnswer }: { locale: Locale; row: Suggestion; busy: boolean; refused: boolean; onAnswer: (action: "accept" | "dismiss") => void }) {
  const reason = useRef<HTMLParagraphElement>(null);
  useEffect(() => { if (refused) reason.current?.focus(); }, [refused]);
  // The reload adds a note to the cards above, which pushes the focused reason off the screen.
  useEffect(() => { if (refused) reason.current?.scrollIntoView({ block: "center" }); }, [refused, row]);
  const vi = locale === "vi";
  const id = `price-${row.slug}`;
  const money = (vnd: number) => formatPrice(vnd, locale, "VND");
  const outlook = ({ units, revenue_vnd }: Outlook) =>
    `${units[0]}–${units[1]} ${vi ? "chiếc" : "units"}, ${money(revenue_vnd[0])}–${money(revenue_vnd[1])}`;
  const size = ({ sku, options, stock, sold }: Line) =>
    `${optionText(options, locale) || sku}: ${vi ? `còn ${stock}, 90 ngày qua bán ${sold}` : `${stock} left, ${sold} sold in 90 days`}`;
  const kept = row.lines.filter((line) => line.new_vnd === null);
  return <section className="admin-panel prices-card" aria-labelledby={id}>
    <div className="prices-card-head"><h3 id={id}>{row.name}</h3>{row.demo && <p><Badge variant="warning">{vi ? "Dữ liệu demo" : "Demo data"}</Badge></p>}</div>
    <p><strong>{vi ? `Đề xuất giảm ${row.percent}%` : `Suggested discount: ${row.percent}%`}</strong></p>
    <p>{vi
      ? `Hàng đã ở kho ${row.age_exact ? "" : "ít nhất "}${row.age_days} ngày, còn ${row.stock} chiếc, 90 ngày qua bán ${row.sold} chiếc.`
      : `In stock for ${row.age_exact ? "" : "at least "}${row.age_days} days, ${row.stock} left, ${row.sold} sold in the last 90 days.`}</p>
    <ul className="prices-lines">{row.lines.map((line) => line.new_vnd !== null && <li key={line.sku}><span>{size(line)}</span>
      <span>{money(line.price_vnd)} → <strong>{money(line.new_vnd)}</strong>
      {line.regular_vnd !== line.price_vnd && (vi ? ` (giá trước các lần giảm: ${money(line.regular_vnd)})` : ` (before earlier reductions: ${money(line.regular_vnd)})`)}</span>
    </li>)}</ul>
    {kept.length > 0 && <details><summary>{vi ? `${kept.length} cỡ, màu khác giữ giá` : `${kept.length} other sizes or colours keep their price`}</summary>
      <ul>{kept.map((line) => <li key={line.sku}>{size(line)}{line.age_days === null && (vi ? ", chưa rõ ngày nhập" : ", arrival date unknown")}</li>)}</ul>
    </details>}
    <div className="prices-outlook"><p>{vi ? "Ước tính 90 ngày tới:" : "Estimate for the next 90 days:"}</p>
    <ul>
      <li>{vi ? "Giữ giá" : "Same price"}: {outlook(row.kept)}</li>
      <li>{vi ? "Giảm giá" : "New price"}: {outlook(row.lowered)}</li>
    </ul></div>
    {row.thin.length > 0 && <p className="notice" data-tone="info">{vi ? "Dữ liệu còn ít" : "Thin data"}: {row.thin.map((reason) => thinReasons[reason][vi ? 0 : 1]).join("; ")}. {vi ? "Ước tính có thể sai nhiều." : "The estimate may be far off."}</p>}
    {/* The press that was refused loses its button, so the focus goes to the reason. */}
    {(refused || row.code_below_floor) && <p className="notice" data-tone={refused ? undefined : "info"} role={refused ? "alert" : undefined} tabIndex={refused ? -1 : undefined} ref={refused ? reason : undefined}>{vi
      ? "Chưa áp dụng được giá này: khi khách dùng mã giảm giá lớn nhất đang chạy, giá mới sẽ thấp hơn mức thấp nhất bạn đặt. Hãy tắt mã đó hoặc sửa giới hạn."
      : "This price cannot be applied now: with the largest discount code running, it would fall below your lowest price. Switch that code off or change the limits."}</p>}
    <div className="staff-actions">
      {!row.code_below_floor && <ConfirmButton locale={locale} disabled={busy} label={vi ? "Áp dụng giá mới" : "Apply new price"}
        title={vi ? `Giảm giá ${row.name}?` : `Lower the price of ${row.name}?`}
        text={vi ? "Giá mới áp dụng ngay cho mọi khách hàng. Bạn có thể hoàn tác ở mục “Giá đã áp dụng” trên trang này." : "The new price applies to every customer at once. You can undo it under “Applied prices” on this page."}
        onConfirm={() => onAnswer("accept")} />}
      <WaitButton type="button" variant="outline" busy={busy} onClick={() => onAnswer("dismiss")}>{vi ? "Bỏ qua" : "Dismiss"}</WaitButton>
    </div>
  </section>;
}

export function AdminPrices({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const [version, setVersion] = useState(0);
  const { data, error, refreshing, setData } = useAdminData<Page>(`/admin/price-suggestions?locale=${locale}&v=${version}`);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [refused, setRefused] = useState("");
  const [limitsMessage, setLimitsMessage] = useState("");
  const list = useRef<HTMLHeadingElement>(null);

  async function save(path: string, method: string, body: object, done: string, fail: (text: string, code?: string) => void, changed: string) {
    if (busy) return false;
    setBusy(true);
    setMessage("");
    setRefused("");
    setLimitsMessage("");
    try {
      setData(await request<Page>(`${path}?locale=${locale}`, { method, body: JSON.stringify(body) }));
      saved(done);
      return true;
    } catch (failure) {
      const conflict = failure instanceof RequestError && failure.status === 409;
      if (conflict) setVersion(version + 1);
      // Without an answer the shop may have changed the price already.
      fail(conflict ? changed : method === "POST" && !(failure instanceof RequestError)
        ? vi ? "Chưa xác nhận được giá. Tải lại trang để kiểm tra trước khi áp dụng." : "Price unconfirmed. Reload the page to check before applying."
        : vi ? "Không lưu được thay đổi." : "Could not save changes.", conflict ? failure.code : undefined);
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function answer(row: Suggestion, action: "accept" | "dismiss") {
    let inCard = false;
    await save(`/admin/price-suggestions/${encodeURIComponent(row.slug)}`, "POST", { action, fingerprint: row.fingerprint },
      action === "accept" ? vi ? `Đã áp dụng giá mới: ${row.name}.` : `New price applied: ${row.name}.` : vi ? `Đã bỏ qua: ${row.name}.` : `Dismissed: ${row.name}.`,
      (text, code) => {
        inCard = code === "price_below_floor_with_code";
        if (inCard) setRefused(row.slug);
        else setMessage(text);
      }, vi ? "Đề xuất này đã thay đổi, lần bấm này không sửa giá nào. Hãy xem lại danh sách." : "This suggestion has changed, so this click changed no price. Review the list again.");
    // The pressed button is gone or out of date.
    if (!inCard) list.current?.focus();
  }

  async function undo(row: Applied) {
    await save(`/admin/price-decisions/${row.id}/undo`, "POST", {}, vi ? `Đã trả lại giá cũ: ${row.name}.` : `Old price is back: ${row.name}.`, setMessage,
      vi ? "Giá này đã được đổi sau khi áp dụng nên không hoàn tác được. Hãy xem lại danh sách." : "This price was changed after it was applied, so it cannot be undone. Review the list again.");
    list.current?.focus();
  }

  return <section className="staff-list">
    <PageHeader title={vi ? "Gợi ý giá" : "Price suggestions"}
      description={data && !data.limits ? vi ? "Bật gợi ý không đổi giá." : "Enabling suggestions leaves prices unchanged." : undefined}
      action={data && <Badge variant={data.limits ? "success" : "secondary"}>{data.limits ? vi ? "Đang bật" : "On" : vi ? "Đang tắt" : "Off"}</Badge>} />
    {error ? <ErrorState title={vi ? "Không tải được gợi ý giá." : "Could not load price suggestions."}
      action={<Button type="button" variant="outline" onClick={() => setVersion(version + 1)}>{vi ? "Thử lại" : "Retry"}</Button>} />
      : !data ? <Loading locale={locale} /> : <div className="prices" data-on={data.limits !== null}>
      {data.limits && <div className="prices-main">
        <h2 ref={list} tabIndex={-1}>{vi ? "Đề xuất" : "Suggestions"} ({data.suggestions.length})</h2>
        <small>{vi ? "Giá chỉ đổi khi bạn áp dụng, và như nhau cho mọi khách hàng. Món đã áp dụng hoặc bỏ qua được xem lại sau 30 ngày." : "A price changes only when you apply it, and is the same for every customer. Goods you applied or dismissed are looked at again after 30 days."}</small>
        {message && <p role="alert">{message}</p>}
        {data.suggestions.length > 0 ? <p>{vi ? "Khoảng ước tính dựa vào số đã bán và giả định giảm 10% thì bán thêm 0–30%. Cửa hàng chưa kiểm chứng giả định này."
          : "The ranges come from past sales and assume that a 10% discount sells 0–30% more. The shop has not tested this assumption."}</p>
          : <Nothing>{vi ? "Không có hàng nào cần giảm giá trong giới hạn này." : "No goods need a lower price within these limits."}</Nothing>}
        {data.suggestions.map((row) => <Card key={row.slug} locale={locale} row={row} busy={busy || refreshing} refused={refused === row.slug} onAnswer={(action) => void answer(row, action)} />)}
        {data.applied.length > 0 && <section className="admin-panel prices-applied" aria-labelledby="applied-prices">
          <h2 id="applied-prices">{vi ? "Giá đã áp dụng" : "Applied prices"}</h2>
          <ul>{data.applied.map((row) => <li key={row.id}>{row.name}
            {row.lines.map((line) => <p key={line.sku}>{optionText(line.options, locale) || line.sku}: {formatPrice(line.old_vnd, locale, "VND")} → <strong>{formatPrice(line.price_vnd, locale, "VND")}</strong></p>)}
            <ConfirmButton locale={locale} disabled={busy || refreshing} label={vi ? `Hoàn tác giá ${row.name}` : `Undo the price of ${row.name}`}
              title={vi ? `Trả lại giá cũ cho ${row.name}?` : `Give ${row.name} its old price back?`}
              text={vi ? "Giá cũ áp dụng lại ngay cho mọi khách hàng." : "The old price applies to every customer again at once."} onConfirm={() => void undo(row)} />
          </li>)}</ul>
        </section>}
        {data.unknown_age.length > 0 && <details className="admin-panel"><summary>{vi ? `Chưa đủ dữ liệu để đánh giá: ${data.unknown_age.length} món` : `Not enough data to judge: ${data.unknown_age.length} goods`}</summary>
          <p>{vi ? "Kho không có ngày nhập của các món này." : "The stock records have no arrival date for these goods."}</p>
          <ul>{data.unknown_age.map((good) => <li key={good.slug}>{good.name}</li>)}</ul>
        </details>}
      </div>}
      <div className="prices-side">
        <LimitsForm key={data.limits?.revision ?? 0} locale={locale} page={data} busy={busy || refreshing} error={limitsMessage}
          onSave={(limits) => void save("/admin/price-limits", "PUT", limits, vi ? "Đã lưu giới hạn." : "Limits saved.", setLimitsMessage,
            vi ? "Giới hạn đã được sửa ở nơi khác. Hãy xem lại bản mới." : "The limits were changed elsewhere. Review the new version.")} />
        <section className="admin-panel prices-rules">
          <h2>{vi ? "Khi nào có gợi ý" : "When goods are suggested"}</h2>
          <ul>
            <li>{vi ? "Hàng đã ở kho từ 60 ngày." : "In stock for 60 days or more."}</li>
            <li>{vi ? "Lượng còn lại đủ bán hơn 180 ngày theo tốc độ 90 ngày qua." : "The stock would last over 180 days at the pace of the last 90."}</li>
          </ul>
          <Link to="/admin/audit">{vi ? "Nhật ký thay đổi" : "Change log"}</Link>
        </section>
      </div>
    </div>}
  </section>;
}
