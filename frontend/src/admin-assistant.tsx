import { useState } from "react";
import type { FormEvent } from "react";
import type { Locale } from "./api";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { RecordCell, RecordList, TableBody, TableCell, TableHead, TableHeader, TableRow } from "./components/ui/table";
import { ErrorState, Loading, Nothing, PageHeader, Rows, WaitButton } from "./states";
import { request, useAdminData } from "./staff-request";
import "./admin-assistant.css";

type AssistantSetting = { enabled: boolean; daily_nanodollars: number | null; monthly_nanodollars: number | null };
type AssistantReport = {
  today_nanodollars: number; month_nanodollars: number; helpful: number; unhelpful: number; corrected: number;
  turns: { id: string; at: string; mode: string; reason: string | null; tools: string[]; stops: string[]; milliseconds: number; nanodollars: number; helpful: boolean | null; corrections: string[] }[];
};

// What the assistant's log records for a turn: why it fell back, what it looked up and how each call to the model ended.
const logWords: Record<string, [string, string]> = {
  disabled: ["đang tắt", "switched off"], bot_paused: ["đang tắt", "switched off"], budget: ["hết mức chi", "spending cap reached"], turn_limit: ["hết lượt trong ngày", "daily turns used up"],
  address_limit: ["mạng này hỏi quá nhiều", "too many from this network"], no_model: ["chưa cài khóa AI", "no AI key set"], timeout: ["quá thời gian", "took too long"],
  unavailable: ["AI không trả lời", "AI unavailable"], session_required: ["phiên đã hết hạn", "session ended"],
  search_products: ["tìm sản phẩm", "product search"], get_products: ["đọc sản phẩm", "product details"], read_answers: ["đọc câu trả lời có sẵn", "shop answers"],
  check_part_fit: ["kiểm tra độ vừa", "fit check"], get_my_orders: ["xem đơn của khách", "customer's orders"], propose_cart_item: ["đề xuất vào giỏ", "cart proposal"], handover_to_staff: ["chuyển nhân viên", "hand over to staff"],
  suggest_service: ["gợi ý dịch vụ xưởng", "workshop suggestion"],
  draft_reply: ["soạn nháp trả lời", "reply draft"], draft_description: ["soạn nháp mô tả", "description draft"], summarise_reviews: ["tóm tắt đánh giá", "review summary"], unfounded: ["không khớp dữ liệu", "not backed by data"], promised: ["chỉ có lời hứa thay cửa hàng", "only promises"],
  tool_use: ["gọi công cụ", "used a tool"], end_turn: ["trả lời xong", "finished"], max_tokens: ["quá dài", "too long"], refusal: ["từ chối", "refused"], none: ["không rõ", "unknown"],
};
const logWord = (code: string, locale: Locale) => logWords[code]?.[locale === "vi" ? 0 : 1] ?? code.replaceAll("_", " ");

function TurnLog({ report, locale, usd }: { report: AssistantReport; locale: Locale; usd: (value: number) => string }) {
  const vi = locale === "vi";
  const language = vi ? "vi-VN" : "en-US";
  const duration = new Intl.NumberFormat(language, { minimumFractionDigits: 1, maximumFractionDigits: 1 });
  const date = new Intl.DateTimeFormat(language, { timeZone: "Asia/Ho_Chi_Minh", dateStyle: "medium", timeStyle: "short" });
  const corrections: Record<string, string> = vi
    ? { price: "giá", stock: "tồn kho", size: "cỡ", offer: "ưu đãi", warranty: "bảo hành", product: "sản phẩm lạ", length: "quá dài", rule: "quy định", delivery: "cách nhận hàng", colour: "màu", parts: "trang bị, thông số", contact: "liên hệ/liên kết", measure: "số đo", promise: "hứa quá quyền", language: "ngôn ngữ" }
    : { price: "price", stock: "stock", size: "size", offer: "offer", warranty: "warranty", product: "unknown product", length: "too long", rule: "shop rule", delivery: "delivery", colour: "colour", parts: "parts and specs", contact: "contact or link", measure: "measure", promise: "promise", language: "language" };
  const modes: Record<string, string> = vi
    ? { model: "AI trả lời", handover: "Chuyển nhân viên", fallback: "Dự phòng", stopped: "Khách dừng" }
    : { model: "AI answer", handover: "Sent to staff", fallback: "Fallback", stopped: "Visitor stopped" };

  const labels = vi ? ["Lúc", "Kết quả", "Chi phí"] : ["Time", "Result", "Cost"];
  const detailLabels = vi ? ["Thời gian", "Công cụ", "Lý do dừng", "Câu bị thay", "Đánh giá"] : ["Duration", "Tools", "Stop reason", "Corrected", "Rating"];
  const details = vi ? "Chi tiết lượt" : "Turn details";
  return report.turns.length === 0 ? <Nothing>{vi ? "Chưa có lượt trò chuyện" : "No turns yet"}</Nothing> : (
    <RecordList aria-labelledby="assistant-log-title" className="assistant-log">
      <TableHeader role="rowgroup"><TableRow role="row">
        {labels.map((label) => <TableHead role="columnheader" key={label}>{label}</TableHead>)}
        {detailLabels.map((label) => <TableHead role="columnheader" className="assistant-log-wide" key={label}>{label}</TableHead>)}
        <TableHead role="columnheader" className="assistant-log-compact">{details}</TableHead>
      </TableRow></TableHeader>
      <TableBody role="rowgroup">{report.turns.map((turn) => {
        const at = date.format(new Date(turn.at));
        const result = [modes[turn.mode] ?? turn.mode, turn.reason && logWord(turn.reason, locale)].filter(Boolean).join(" · ");
        const values = [
          duration.format(turn.milliseconds / 1000) + " s",
          turn.tools.map((tool) => logWord(tool, locale)).join(", ") || "—",
          turn.stops.map((stop) => logWord(stop, locale)).join(", ") || "—",
          turn.corrections.map((kind) => corrections[kind] ?? kind).join(", ") || "—",
          turn.helpful === null ? "—" : turn.helpful ? (vi ? "Hữu ích" : "Helpful") : (vi ? "Chưa hữu ích" : "Not helpful"),
        ];
        return <TableRow role="row" key={turn.id}>
          <RecordCell label={labels[0]}><time dateTime={turn.at}>{at}</time></RecordCell>
          <RecordCell label={labels[1]}><span>{result}</span></RecordCell>
          <RecordCell label={labels[2]} className="assistant-cost"><span>{usd(turn.nanodollars)}</span></RecordCell>
          {detailLabels.map((label, index) => <TableCell role="cell" className="assistant-log-wide" key={label}>{values[index]}</TableCell>)}
          <TableCell role="cell" className="assistant-log-compact">
            <details>
              <summary aria-label={[details, at, result].join(", ")}>{details}</summary>
              <dl>{detailLabels.map((label, index) => <div key={label}><dt>{label}</dt><dd>{values[index]}</dd></div>)}</dl>
            </details>
          </TableCell>
        </TableRow>;
      })}</TableBody>
    </RecordList>
  );
}

export function AssistantSettings({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const [settingsVersion, retrySettings] = useState(0);
  const [reportVersion, retryReport] = useState(0);
  const { data, error, refreshing, setData } = useAdminData<AssistantSetting>(settingsVersion ? "/admin/assistant?v=" + settingsVersion : "/admin/assistant");
  const { data: report, error: reportError, refreshing: reportRefreshing } = useAdminData<AssistantReport>(reportVersion ? "/admin/assistant/turns?v=" + reportVersion : "/admin/assistant/turns");
  const [saving, setSaving] = useState<"switch" | "caps">();
  const [switchFailed, setSwitchFailed] = useState(false);
  const [capsFailed, setCapsFailed] = useState(false);
  const [saved, setSaved] = useState<AssistantSetting>();
  const decimal = (value: number, digits: number) => new Intl.NumberFormat(vi ? "vi-VN" : "en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits }).format(value);
  const usd = (nanodollars: number) => "US$" + decimal(nanodollars / 1e9, 4);
  const capText = (name: string, value: number | null) => name + ": " + (value === null ? (vi ? "không giới hạn" : "no cap") : "US$" + decimal(value / 1e9, 2));
  const settingsLoading = !data && (!error || refreshing);
  const reportLoading = !report && (!reportError || reportRefreshing);
  const today = vi ? "Hôm nay" : "Today";
  const month = vi ? "Tháng này" : "This month";
  const periods = [
    { name: "daily", label: vi ? "Mức chi tối đa mỗi ngày (US$)" : "Daily spending cap (US$)", period: today, cap: data?.daily_nanodollars, spent: report?.today_nanodollars },
    { name: "monthly", label: vi ? "Mức chi tối đa mỗi tháng (US$)" : "Monthly spending cap (US$)", period: month, cap: data?.monthly_nanodollars, spent: report?.month_nanodollars },
  ];

  async function save(kind: "switch" | "caps", change: Partial<AssistantSetting>) {
    if (saving) return;
    setSaving(kind);
    const setFailed = kind === "caps" ? setCapsFailed : setSwitchFailed;
    setFailed(false);
    if (kind === "caps") setSaved(undefined);
    try {
      const updated = await request<AssistantSetting>("/admin/assistant", { method: "PATCH", body: JSON.stringify(change) });
      setData(updated);
      if (kind === "caps") setSaved(updated);
    } catch {
      setFailed(true);
    } finally {
      setSaving(undefined);
    }
  }

  function saveCaps(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = new FormData(event.currentTarget);
    const cap = (name: string) => values.get(name) ? Math.round(Number(values.get(name)) * 100) * 1e7 : null;
    void save("caps", { daily_nanodollars: cap("daily"), monthly_nanodollars: cap("monthly") });
  }

  return <div className="assistant-admin">
    <PageHeader title={vi ? "Trợ lý AI" : "AI assistant"} />
    <div className="assistant-admin-grid">
      <section className="assistant-admin-panel" aria-labelledby="assistant-settings-title">
        <h2 id="assistant-settings-title">{vi ? "Cài đặt và hạn mức" : "Settings and spending caps"}</h2>
        {settingsLoading && <><p className="assistant-muted">{vi ? "Đang tải hạn mức…" : "Loading caps…"}</p><Loading locale={locale} rows={2} /></>}
        {error && !refreshing && <ErrorState title={vi ? "Không tải được hạn mức." : "Couldn’t load caps."}
          action={<Button variant="outline" onClick={() => retrySettings((version) => version + 1)}>{vi ? "Tải lại hạn mức" : "Retry caps"}</Button>} />}
        {data && <>
          <div className="assistant-switch">
            <Button type="button" variant="outline" role="switch" aria-checked={data.enabled} aria-disabled={!!saving}
              aria-describedby="assistant-switch-effect" onClick={() => void save("switch", { enabled: !data.enabled })}>
              {vi ? "Cho phép trợ lý AI" : "Enable AI assistant"}
            </Button>
            <strong role="status">{data.enabled ? (vi ? "Đang bật" : "On") : (vi ? "Đang tắt" : "Off")}</strong>
          </div>
          <p id="assistant-switch-effect" className="assistant-muted">{vi ? "Tắt AI sẽ dừng lượt AI mới. Khách vẫn có thể lọc xe và nhắn nhân viên." : "Turning off AI blocks new AI turns. Customers can still filter bikes and message staff."}</p>
          {switchFailed && <p role="alert">{vi ? "Chưa đổi được trạng thái trợ lý." : "Couldn’t change the assistant status."}</p>}
          <form className="assistant-caps" onSubmit={saveCaps} aria-describedby="assistant-cap-hint">
            {periods.map(({ name, label, period, cap, spent }) => <div className="assistant-cap" key={name}>
              {spent !== undefined && <p className="assistant-spend-inline"><span>{period}</span><strong>{usd(spent)}</strong></p>}
              <label>{label}<Input name={name} type="number" min="0" max="100" step="0.01" defaultValue={cap == null ? "" : cap / 1e9}
                onInvalid={(event) => event.currentTarget.setCustomValidity(vi ? "Nhập số từ 0 đến 100 US$, tối đa hai chữ số thập phân." : "Enter 0 to 100 US dollars, with up to two decimal places.")}
                onInput={(event) => event.currentTarget.setCustomValidity("")} /></label>
            </div>)}
            <p id="assistant-cap-hint" className="assistant-muted">{vi ? "Để trống là không giới hạn. Nhập 0 để chặn chi phí mới." : "Leave empty for no cap. Enter 0 to block new charges."}</p>
            <WaitButton type="submit" busy={saving === "caps"} disabled={saving === "switch"}>{vi ? "Lưu mức chi" : "Save caps"}</WaitButton>
            {capsFailed && <p role="alert">{vi ? "Chưa lưu được hạn mức." : "Couldn’t save caps."}</p>}
            {saved && <p role="status">{vi ? "Đã lưu mức chi." : "Caps saved."} {capText(vi ? "Mỗi ngày" : "Per day", saved.daily_nanodollars)}, {capText(vi ? "mỗi tháng" : "per month", saved.monthly_nanodollars)}.</p>}
          </form>
        </>}
      </section>
      <section className="assistant-admin-panel assistant-usage" aria-labelledby="assistant-usage-title">
        <h2 id="assistant-usage-title">{vi ? "Chi phí và phản hồi" : "Spend and feedback"}</h2>
        {reportLoading && (settingsLoading ? <Rows count={2} /> : <Loading locale={locale} rows={2} />)}
        {reportError && !reportRefreshing && <ErrorState title={vi ? "Không tải được nhật ký AI." : "Couldn’t load AI log."}
          action={<Button variant="outline" onClick={() => retryReport((version) => version + 1)}>{vi ? "Tải lại nhật ký" : "Retry log"}</Button>} />}
        {report && <>
          <dl className={data ? "assistant-spend assistant-spend-paired" : "assistant-spend"}>
            <div><dt>{today}</dt><dd>{usd(report.today_nanodollars)}</dd></div>
            <div><dt>{month}</dt><dd>{usd(report.month_nanodollars)}</dd></div>
          </dl>
          <h3>{vi ? "Phản hồi tháng này" : "Feedback this month"}</h3>
          <dl className="assistant-feedback">
            <div><dt>{vi ? "Hữu ích" : "Helpful"}</dt>{" "}<dd>{report.helpful}</dd></div>
            <div><dt>{vi ? "Chưa hữu ích" : "Not helpful"}</dt>{" "}<dd>{report.unhelpful}</dd></div>
            <div><dt>{vi ? "Có câu bị thay" : "Corrected answers"}</dt>{" "}<dd>{report.corrected}</dd></div>
          </dl>
        </>}
      </section>
    </div>
    {report && <section className="assistant-log-panel" aria-labelledby="assistant-log-title">
      <h2 id="assistant-log-title">{vi ? "Lượt trò chuyện gần đây" : "Recent turns"}</h2>
      <p className="assistant-muted">{vi ? "50 lượt gần nhất, không lưu nội dung chat trong bảng này" : "Latest 50 turns; this table holds no chat text"}</p>
      <TurnLog report={report} locale={locale} usd={usd} />
    </section>}
  </div>;
}
