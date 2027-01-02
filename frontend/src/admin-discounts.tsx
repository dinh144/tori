import { useId, useRef, useState } from "react";
import type { FormEvent } from "react";
import { flushSync } from "react-dom";
import type { Locale } from "./api";
import { Badge } from "./components/ui/badge";
import { Button } from "./components/ui/button";
import { RecordCell, RecordList, TableBody, TableHead, TableHeader, TableRow } from "./components/ui/table";
import { request, RequestError, useAdminData } from "./staff-request";
import { useLeaveQuestion } from "./confirm-button";
import { ErrorState, Loading, Nothing, PageHeader, Rows, WaitButton } from "./states";
import "./admin-discounts.css";

type DiscountKind = "percent" | "fixed";

type PolicyView = {
  cap_bps: number;
  revision: number;
};

type CodeUpdate = {
  kind: DiscountKind;
  value: number;
  revision: number;
  stackable: boolean;
  active: boolean;
  starts_at: string;
  ends_at: string | null;
};

type CodeView = CodeUpdate & { code: string };

type Notice = { tone: "status" | "alert"; text: string };

const CODE_PATTERN = /^[A-Z0-9_-]{1,40}$/;

function bpsToPercent(bps: number): string {
  return String(bps / 100);
}

function percentToBps(raw: string): number {
  return Math.round(Number(raw) * 100);
}

// Chuyển ISO từ backend sang chuỗi YYYY-MM-DDTHH:mm theo giờ Việt Nam (không phụ thuộc múi giờ máy/CI)
function toLocalInput(iso: string | null): string {
  if (!iso) return "";
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Ho_Chi_Minh",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).formatToParts(new Date(iso));
  const get = (type: string) => parts.find((p) => p.type === type)?.value ?? "00";
  return `${get("year")}-${get("month")}-${get("day")}T${get("hour")}:${get("minute")}`;
}

// Gắn rõ múi giờ +07:00 để backend luôn nhận được timestamp có utcoffset
function fromLocalInput(raw: string): string | null {
  const trimmed = raw.trim();
  if (!trimmed) return null;
  return trimmed.length === 16 ? `${trimmed}:00+07:00` : `${trimmed}+07:00`;
}

function submillisecondMicros(iso: string): number {
  const fraction = iso.match(/:\d{2}\.(\d+)/)?.[1] ?? "";
  return Number(fraction.padEnd(6, "0").slice(3, 6));
}

function formatTime(iso: string | null, locale: Locale): string {
  if (!iso) return locale === "vi" ? "Không giới hạn" : "No end date";
  return new Intl.DateTimeFormat(locale, {
    dateStyle: "medium",
    timeStyle: "short",
    timeZone: "Asia/Ho_Chi_Minh",
  }).format(new Date(iso));
}

function formatValue(kind: DiscountKind, value: number, locale: Locale): string {
  if (kind === "percent") return new Intl.NumberFormat(locale, { style: "percent", maximumFractionDigits: 2 }).format(value / 10_000);
  return new Intl.NumberFormat(locale, { style: "currency", currency: "VND" }).format(value);
}

function validateAndBuildPayload(
  form: FormData,
  kind: DiscountKind,
  revision: number,
  vi: boolean,
  existing?: CodeView,
): { payload?: CodeUpdate; error?: string } {
  const rawValue = String(form.get("value") ?? "").trim();
  let value: number;
  if (kind === "percent") {
    value = percentToBps(rawValue);
    if (!Number.isFinite(value) || value < 1 || value > 10_000) {
      return { error: vi ? "Phần trăm giảm phải lớn hơn 0 và không quá 100%." : "Percentage must be greater than 0 and at most 100%." };
    }
  } else {
    value = Number(rawValue);
    if (!Number.isInteger(value) || value < 1) {
      return { error: vi ? "Số tiền giảm cố định phải là số nguyên dương (VND)." : "Fixed amount must be a positive integer (VND)." };
    }
  }

  const startInput = String(form.get("starts_at") ?? "");
  const endInput = String(form.get("ends_at") ?? "");
  const startsAt = existing && startInput === toLocalInput(existing.starts_at)
    ? existing.starts_at : fromLocalInput(startInput);
  if (!startsAt) {
    return { error: vi ? "Vui lòng chọn ngày bắt đầu." : "Please choose a start date." };
  }
  const endsAt = existing && endInput === toLocalInput(existing.ends_at)
    ? existing.ends_at : fromLocalInput(endInput);
  if (endsAt) {
    const durationMs = Date.parse(endsAt) - Date.parse(startsAt);
    const positive = durationMs > 0 || (durationMs === 0 && submillisecondMicros(endsAt) > submillisecondMicros(startsAt));
    if (!positive) {
      return { error: vi ? "Ngày kết thúc phải sau ngày bắt đầu." : "End date must be after start date." };
    }
  }

  return {
    payload: {
      kind,
      value,
      revision,
      stackable: form.get("stackable") === "on",
      active: form.get("active") === "on",
      starts_at: startsAt,
      ends_at: endsAt,
    },
  };
}

function codeState(row: CodeView, vi: boolean): { tone: "success" | "secondary"; text: string } {
  const now = Date.now();
  if (!row.active) return { tone: "secondary", text: vi ? "Đã tắt" : "Inactive" };
  if (Date.parse(row.starts_at) > now) return { tone: "secondary", text: vi ? "Chưa bắt đầu" : "Scheduled" };
  if (row.ends_at && Date.parse(row.ends_at) <= now) return { tone: "secondary", text: vi ? "Đã hết hạn" : "Expired" };
  return { tone: "success", text: vi ? "Đang hoạt động" : "Active" };
}

const stacking = (stackable: boolean, vi: boolean) =>
  stackable ? (vi ? "Cho cộng dồn" : "Stackable") : (vi ? "Không cộng dồn" : "Non-stackable");

function NoticeLine({ notice }: { notice: Notice }) {
  return <p role={notice.tone} className="notice" data-tone={notice.tone === "status" ? "success" : undefined}>{notice.text}</p>;
}

/** Creates a code, or edits `row`. */
function CodeForm({ row, locale, busy, locked, onSave }: {
  row?: CodeView;
  locale: Locale;
  busy: boolean;
  locked: boolean;
  onSave: (code: string, payload: CodeUpdate) => void;
}) {
  const vi = locale === "vi";
  const id = useId();
  const initialValue = !row ? "" : row.kind === "percent" ? bpsToPercent(row.value) : String(row.value);
  const [kind, setKind] = useState<DiscountKind>(row?.kind ?? "percent");
  const [value, setValue] = useState(initialValue);
  const [starts, setStarts] = useState(() => toLocalInput(row ? row.starts_at : new Date().toISOString()));
  const [ends, setEnds] = useState(() => toLocalInput(row?.ends_at ?? null));
  const [clientError, setClientError] = useState("");

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (locked) return;
    setClientError("");
    const form = new FormData(event.currentTarget);
    const code = row?.code ?? String(form.get("code") ?? "").normalize("NFKC").trim().toUpperCase();
    if (!row && !CODE_PATTERN.test(code)) {
      setClientError(vi
        ? "Mã chỉ gồm chữ không dấu, số, dấu gạch ngang (-) hoặc gạch dưới (_), tối đa 40 ký tự."
        : "Code must be 1–40 characters using A–Z, 0–9, hyphen (-), or underscore (_).");
      return;
    }
    const result = validateAndBuildPayload(form, kind, row?.revision ?? 0, vi, row);
    if (result.error || !result.payload) {
      setClientError(result.error ?? "");
      return;
    }
    onSave(code, result.payload);
  }

  return (
    <form className="discount-form" onSubmit={handleSubmit}>
      {!row && <label>
        {vi ? "Mã giảm giá" : "Code"}
        <input name="code" required maxLength={40} placeholder="TORI10" autoCapitalize="characters" />
      </label>}
      <label>
        {vi ? "Loại giảm" : "Type"}
        <select
          name="kind"
          value={kind}
          onChange={(e) => {
            const nextKind = e.target.value as DiscountKind;
            setKind(nextKind);
            setValue(nextKind === row?.kind ? initialValue : "");
          }}
        >
          <option value="percent">{vi ? "Phần trăm (%)" : "Percentage (%)"}</option>
          <option value="fixed">{vi ? "Số tiền cố định (VND)" : "Fixed amount (VND)"}</option>
        </select>
      </label>
      <label>
        {kind === "percent" ? (vi ? "Giá trị (%)" : "Value (%)") : (vi ? "Giá trị (VND)" : "Value (VND)")}
        <input
          name="value"
          type="number"
          required
          step={kind === "percent" ? "0.01" : "1"}
          min={kind === "percent" ? "0.01" : "1"}
          max={kind === "percent" ? "100" : undefined}
          value={value}
          onChange={(e) => setValue(e.target.value)}
        />
      </label>
      <div>
        <label>
          {vi ? "Ngày bắt đầu" : "Starts at"}
          <input name="starts_at" type="datetime-local" required aria-describedby={`${id}-starts`} value={starts} onChange={(e) => setStarts(e.target.value)} />
        </label>
        <small id={`${id}-starts`}>{starts && formatTime(fromLocalInput(starts), locale)} {vi ? "(giờ Việt Nam)" : "(Vietnam time)"}</small>
      </div>
      <div>
        <label>
          {vi ? "Ngày kết thúc" : "Ends at"}
          <input name="ends_at" type="datetime-local" aria-describedby={`${id}-ends`} value={ends} onChange={(e) => setEnds(e.target.value)} />
        </label>
        <small id={`${id}-ends`}>{formatTime(fromLocalInput(ends), locale)}</small>
      </div>
      <label className="discount-check">
        <input name="stackable" type="checkbox" defaultChecked={row?.stackable} />
        {vi ? "Cho cộng dồn" : "Stackable"}
      </label>
      <label className="discount-check">
        <input name="active" type="checkbox" defaultChecked={row?.active ?? true} />
        {vi ? "Đang bật" : "Active"}
      </label>
      {clientError && <p role="alert">{clientError}</p>}
      <WaitButton type="submit" busy={busy} disabled={locked}>
        {row ? (vi ? "Lưu thay đổi" : "Save changes") : (vi ? "Tạo mã" : "Create code")}
      </WaitButton>
    </form>
  );
}

export function AdminDiscounts({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const policy = useAdminData<PolicyView>("/admin/discount-policy");
  const codes = useAdminData<CodeView[]>("/admin/discount-codes");

  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [policyNotice, setPolicyNotice] = useState<Notice | null>(null);
  const [createNotice, setCreateNotice] = useState<Notice | null>(null);
  const [rowNotice, setRowNotice] = useState<(Notice & { code: string }) | null>(null);

  const [capOpen, setCapOpen] = useState(false);
  // "new" cannot be a code: codes are upper case.
  const [selected, setSelected] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const title = useRef<HTMLHeadingElement>(null);

  const editing = codes.data?.find((row) => row.code === selected);
  // A save gives the code a new revision, and with it a new form.
  const form = `${selected}:${editing?.revision}`;
  const typedIn = useRef("");
  const { leave, question } = useLeaveQuestion(locale);

  function open(code: string) {
    leave(code !== selected && typedIn.current === form, () => {
      if (code !== selected) typedIn.current = "";
      flushSync(() => {
        setSelected(code);
        setCreateNotice(null);
        setRowNotice(null);
      });
      title.current?.focus();
    });
  }

  function close() {
    const from = selected;
    flushSync(() => setSelected(null));
    document.getElementById(from === "new" ? "discount-create" : `discount-edit-${from}`)?.focus();
  }

  function showCap(next: boolean) {
    flushSync(() => setCapOpen(next));
    document.getElementById(next ? "discount-cap" : "discount-cap-edit")?.focus();
  }

  const tried = (text: string) => vi ? ` Bạn đã nhập: ${text}.` : ` You entered: ${text}.`;

  async function reloadPolicy(): Promise<boolean> {
    try {
      policy.setData(await request<PolicyView>("/admin/discount-policy"));
      return true;
    } catch {
      return false;
    }
  }

  async function reloadCodes(): Promise<boolean> {
    try {
      codes.setData(await request<CodeView[]>("/admin/discount-codes"));
      return true;
    } catch {
      return false;
    }
  }

  async function savePolicy(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busyKey !== null || !policy.data) return;
    const raw = String(new FormData(event.currentTarget).get("cap_percent") ?? "").trim();
    const capBps = percentToBps(raw);
    if (!Number.isFinite(capBps) || capBps < 0 || capBps > 10_000) {
      setPolicyNotice({
        tone: "alert",
        text: vi ? "Trần giảm giá phải từ 0% đến 100%." : "Discount cap must be between 0% and 100%.",
      });
      return;
    }

    setBusyKey("policy");
    setPolicyNotice(null);
    try {
      const updated = await request<PolicyView>("/admin/discount-policy", {
        method: "PUT",
        body: JSON.stringify({ cap_bps: capBps, revision: policy.data.revision }),
      });
      policy.setData(updated);
      setPolicyNotice({ tone: "status", text: vi ? "Đã lưu trần giảm giá." : "Saved discount cap." });
      showCap(false);
    } catch (e) {
      if (e instanceof RequestError && e.status === 409) {
        const reloaded = await reloadPolicy();
        setPolicyNotice({
          tone: "alert",
          text: reloaded
            ? (vi
              ? "Trần giảm giá đã thay đổi. Kiểm tra mức mới trước khi lưu."
              : "Discount cap changed. Check the new cap before saving.") + tried(formatValue("percent", capBps, locale))
            : vi
              ? "Trần giảm giá đã thay đổi bởi phiên khác nhưng không tải lại được bản mới nhất. Vui lòng tải lại trang (F5)."
              : "Discount cap changed elsewhere, but the latest data could not be reloaded. Please refresh the page (F5).",
        });
      } else {
        setPolicyNotice({
          tone: "alert",
          text: vi ? "Không lưu được trần giảm giá." : "Could not save discount cap.",
        });
      }
    } finally {
      setBusyKey(null);
    }
  }

  async function createCode(normalizedCode: string, payload: CodeUpdate) {
    if (busyKey !== null) return;
    setCreateNotice(null);
    setBusyKey("create");
    try {
      await request<CodeView>(`/admin/discount-codes/${encodeURIComponent(normalizedCode)}`, {
        method: "PUT",
        body: JSON.stringify(payload),
      });
      setRowNotice({
        code: normalizedCode,
        tone: "status",
        text: vi ? `Đã tạo mã ${normalizedCode}.` : `Created code ${normalizedCode}.`,
      });
      close();
      await reloadCodes();
    } catch (e) {
      if (e instanceof RequestError && e.status === 409) {
        const reloaded = await reloadCodes();
        setCreateNotice({
          tone: "alert",
          text: reloaded
            ? vi
              ? "Mã này đã tồn tại hoặc vừa thay đổi. Đã tải lại bản mới nhất, vui lòng kiểm tra trước khi lưu."
              : "This code already exists or changed elsewhere. Reloaded latest data; please review before saving."
            : vi
              ? "Mã này đã tồn tại hoặc vừa thay đổi nhưng không tải lại được bản mới nhất. Vui lòng tải lại trang (F5)."
              : "This code already exists or changed elsewhere, but the latest data could not be reloaded. Please refresh the page (F5).",
        });
      } else if (e instanceof RequestError && e.status === 422) {
        setCreateNotice({
          tone: "alert",
          text: vi ? "Dữ liệu mã giảm giá không hợp lệ." : "Invalid discount code data.",
        });
      } else {
        setCreateNotice({
          tone: "alert",
          text: vi ? "Không thể tạo mã giảm giá." : "Could not create discount code.",
        });
      }
    } finally {
      setBusyKey(null);
    }
  }

  async function updateCode(code: string, payload: CodeUpdate) {
    if (busyKey !== null) return;
    setBusyKey(code);
    setRowNotice(null);
    try {
      const updated = await request<CodeView>(`/admin/discount-codes/${encodeURIComponent(code)}`, {
        method: "PUT",
        body: JSON.stringify(payload),
      });
      if (codes.data) {
        codes.setData(codes.data.map((item) => (item.code === code ? updated : item)));
      }
      setRowNotice({ code, tone: "status", text: vi ? "Đã lưu thay đổi." : "Saved changes." });
    } catch (e) {
      if (e instanceof RequestError && e.status === 409) {
        const reloaded = await reloadCodes();
        const entered = `${formatValue(payload.kind, payload.value, locale)} · ${formatTime(payload.starts_at, locale)} → ${formatTime(payload.ends_at, locale)}`;
        setRowNotice({
          code,
          tone: "alert",
          text: reloaded
            ? (vi
              ? "Mã này đã bị thay đổi bởi phiên khác. Đã tải lại bản mới nhất, vui lòng kiểm tra trước khi lưu."
              : "This code changed elsewhere. Reloaded latest data; please review before saving.") + (selected === code ? tried(entered) : "")
            : vi
              ? "Mã này đã bị thay đổi bởi phiên khác nhưng không tải lại được bản mới nhất. Vui lòng tải lại trang (F5)."
              : "This code changed elsewhere, but the latest data could not be reloaded. Please refresh the page (F5).",
        });
      } else if (e instanceof RequestError && e.status === 422) {
        setRowNotice({
          code,
          tone: "alert",
          text: vi ? "Dữ liệu không hợp lệ (kiểm tra lại giá trị hoặc ngày hiệu lực)." : "Invalid data (check value or date range).",
        });
      } else {
        setRowNotice({
          code,
          tone: "alert",
          text: vi ? "Không thể lưu thay đổi." : "Could not save changes.",
        });
      }
    } finally {
      setBusyKey(null);
    }
  }

  async function toggleCode(row: CodeView) {
    await updateCode(row.code, {
      kind: row.kind,
      value: row.value,
      revision: row.revision,
      stackable: row.stackable,
      active: !row.active,
      starts_at: row.starts_at,
      ends_at: row.ends_at,
    });
  }

  const query = search.trim().toLowerCase();
  const filteredCodes = (codes.data ?? []).filter((row) =>
    query ? row.code.toLowerCase().includes(query) : true,
  );

  const locked = busyKey !== null;
  const columns = vi ? ["Mã", "Mức giảm", "Hiệu lực", "Trạng thái", "Thao tác"] : ["Code", "Discount", "Valid", "Status", "Actions"];

  return (
    <>
      <PageHeader
        title={vi ? "Mã giảm giá" : "Discount codes"}
        action={selected !== "new" && <Button id="discount-create" type="button" disabled={locked} onClick={() => open("new")}>{vi ? "Tạo mã" : "Create code"}</Button>}
      />
      <div className="discounts">
        <section className="admin-panel discount-cap-panel">
          <h2>{vi ? "Trần giảm giá toàn cửa hàng" : "Store-wide discount cap"}</h2>
          {policy.error ? (
            <ErrorState
              title={vi ? "Không thể tải trần giảm giá." : "Could not load discount cap."}
              action={<Button type="button" variant="outline" onClick={() => void reloadPolicy()}>{vi ? "Thử lại" : "Retry"}</Button>}
            />
          ) : !policy.data ? (
            <Loading locale={locale} rows={1} />
          ) : (
            <>
              <strong>{formatValue("percent", policy.data.cap_bps, locale)}</strong>
              <p><small>{vi ? "Giới hạn tổng mức giảm của các mã." : "Limits the total discount from all codes."}</small></p>
              {capOpen ? (
                <form className="discount-form" key={policy.data.revision} onSubmit={(e) => void savePolicy(e)}>
                  <label>
                    {vi ? "Mức trần tối đa (%)" : "Maximum cap (%)"}
                    <input
                      id="discount-cap"
                      name="cap_percent"
                      type="number"
                      required
                      step="0.01"
                      min="0"
                      max="100"
                      defaultValue={bpsToPercent(policy.data.cap_bps)}
                    />
                  </label>
                  <div className="discount-actions">
                    <WaitButton type="submit" busy={busyKey === "policy"} disabled={locked}>
                      {vi ? "Lưu trần giảm giá" : "Save cap"}
                    </WaitButton>
                    <Button type="button" variant="ghost" onClick={() => { setPolicyNotice(null); showCap(false); }}>{vi ? "Hủy" : "Cancel"}</Button>
                  </div>
                </form>
              ) : (
                <Button id="discount-cap-edit" type="button" variant="outline" onClick={() => { setPolicyNotice(null); showCap(true); }}>{vi ? "Sửa mức trần" : "Edit cap"}</Button>
              )}
            </>
          )}
          {policyNotice && <NoticeLine notice={policyNotice} />}
        </section>

        <section className="admin-panel discount-list" aria-label={vi ? "Danh sách mã giảm giá" : "Discount code list"}>
          <label className="discount-search">
            {vi ? "Tìm theo mã" : "Search by code"}
            <input
              type="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder={vi ? "Nhập mã cần tìm…" : "Type code to filter…"}
            />
          </label>
          {rowNotice && rowNotice.code !== selected && <NoticeLine notice={{ tone: rowNotice.tone, text: rowNotice.text.includes(rowNotice.code) ? rowNotice.text : `${rowNotice.code}: ${rowNotice.text}` }} />}
          {codes.error ? (
            <ErrorState
              title={vi ? "Không thể tải danh sách mã giảm giá." : "Could not load discount codes."}
              action={<Button type="button" variant="outline" onClick={() => void reloadCodes()}>{vi ? "Thử lại" : "Retry"}</Button>}
            />
          ) : !codes.data ? (
            !policy.data && !policy.error ? <Rows count={4} /> : <Loading locale={locale} />
          ) : !codes.data.length ? (
            <Nothing>{vi ? "Chưa có mã giảm giá." : "No discount codes yet."}</Nothing>
          ) : !filteredCodes.length ? (
            <Nothing next={<Button type="button" variant="outline" onClick={() => setSearch("")}>{vi ? "Xóa lọc" : "Clear"}</Button>}>{vi ? "Không tìm thấy mã." : "No matching codes."}</Nothing>
          ) : (
            <RecordList className="discount-table" aria-label={vi ? "Mã giảm giá" : "Discount codes"}>
              <TableHeader role="rowgroup"><TableRow role="row">{columns.map((name) => <TableHead key={name}>{name}</TableHead>)}</TableRow></TableHeader>
              <TableBody role="rowgroup">{filteredCodes.map((row) => {
                const state = codeState(row, vi);
                return <TableRow role="row" key={row.code}>
                  <TableHead role="rowheader" scope="row">{row.code}</TableHead>
                  <RecordCell label={columns[1]}><span>{formatValue(row.kind, row.value, locale)}<small>{stacking(row.stackable, vi)}</small></span></RecordCell>
                  <RecordCell label={columns[2]}><span>{formatTime(row.starts_at, locale)}<small>→ {formatTime(row.ends_at, locale)}</small></span></RecordCell>
                  <RecordCell label={columns[3]}><Badge variant={state.tone}>{state.text}</Badge></RecordCell>
                  <RecordCell label=""><div className="discount-actions">
                    <Button id={`discount-edit-${row.code}`} type="button" variant="outline" disabled={locked} aria-label={vi ? `Sửa ${row.code}` : `Edit ${row.code}`} onClick={() => open(row.code)}>{vi ? "Sửa" : "Edit"}</Button>
                    <WaitButton type="button" variant="ghost" busy={busyKey === row.code} disabled={locked} aria-label={row.active ? (vi ? `Tắt mã ${row.code}` : `Disable ${row.code}`) : (vi ? `Bật lại ${row.code}` : `Enable ${row.code}`)} onClick={() => void toggleCode(row)}>
                      {row.active ? (vi ? "Tắt mã" : "Disable") : (vi ? "Bật lại" : "Enable")}
                    </WaitButton>
                  </div></RecordCell>
                </TableRow>;
              })}</TableBody>
            </RecordList>
          )}
        </section>

        {(selected === "new" || editing) && (
          <section className="admin-panel discount-editor" key={selected} onInput={() => { typedIn.current = form; }}>
            <div className="discount-editor-head">
              <h2 ref={title} tabIndex={-1}>{editing ? (vi ? `Sửa mã ${editing.code}` : `Edit ${editing.code}`) : (vi ? "Tạo mã giảm giá mới" : "Create discount code")}</h2>
              <Button type="button" variant="ghost" onClick={close}>{vi ? "Đóng" : "Close"}</Button>
            </div>
            {editing && rowNotice?.code === editing.code && <NoticeLine notice={rowNotice} />}
            {createNotice && <NoticeLine notice={createNotice} />}
            <CodeForm
              key={editing?.revision}
              row={editing}
              locale={locale}
              busy={busyKey === (editing?.code ?? "create")}
              locked={locked}
              onSave={(code, payload) => void (editing ? updateCode(code, payload).then(() => title.current?.focus()) : createCode(code, payload))}
            />
          </section>
        )}
      </div>
      {question}
    </>
  );
}
