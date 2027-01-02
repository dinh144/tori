import { useState } from "react";
import type { FormEvent } from "react";
import type { Locale } from "./api";
import { Button } from "./components/ui/button";
import { request, RequestError, useAdminData } from "./staff-request";
import { Loading, Nothing, Rows, WaitButton } from "./states";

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

function CodeRow({
  row,
  locale,
  busy,
  locked,
  notice,
  onSave,
  onToggle,
}: {
  row: CodeView;
  locale: Locale;
  busy: boolean;
  locked: boolean;
  notice?: Notice;
  onSave: (code: string, payload: CodeUpdate) => Promise<void>;
  onToggle: (row: CodeView) => Promise<void>;
}) {
  const vi = locale === "vi";
  const now = Date.now();
  const state = !row.active ? (vi ? "Đã tắt" : "Inactive")
    : Date.parse(row.starts_at) > now ? (vi ? "Chưa bắt đầu" : "Scheduled")
    : row.ends_at && Date.parse(row.ends_at) <= now ? (vi ? "Đã hết hạn" : "Expired")
    : (vi ? "Đang hoạt động" : "Active");
  const initialValue = row.kind === "percent" ? bpsToPercent(row.value) : String(row.value);
  const [kind, setKind] = useState<DiscountKind>(row.kind);
  const [value, setValue] = useState(initialValue);
  const [clientError, setClientError] = useState("");

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (locked) return;
    setClientError("");
    const result = validateAndBuildPayload(new FormData(event.currentTarget), kind, row.revision, vi, row);
    if (result.error || !result.payload) {
      setClientError(result.error ?? "");
      return;
    }
    void onSave(row.code, result.payload);
  }

  return (
    <section className="admin-panel">
      <div className="staff-actions">
        <h2>{row.code}</h2>
        <span>
          {formatValue(row.kind, row.value, locale)} ·{" "}
          {state} ·{" "}
          {row.stackable ? (vi ? "Cho cộng dồn" : "Stackable") : (vi ? "Không cộng dồn" : "Non-stackable")}
        </span>
        <WaitButton type="button" busy={busy} disabled={locked} onClick={() => void onToggle(row)}>
          {row.active ? (vi ? "Tắt mã" : "Disable") : (vi ? "Bật lại" : "Enable")}
        </WaitButton>
      </div>
      <p>
        {vi ? "Hiệu lực" : "Valid"}: {formatTime(row.starts_at, locale)} → {formatTime(row.ends_at, locale)}
      </p>
      <form className="staff-actions" onSubmit={handleSubmit}>
        <label>
          {vi ? "Loại giảm" : "Type"}
          <select
            name="kind"
            value={kind}
            onChange={(e) => {
              const nextKind = e.target.value as DiscountKind;
              setKind(nextKind);
              setValue(nextKind === row.kind ? initialValue : "");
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
        <label>
          {vi ? "Ngày bắt đầu" : "Starts at"}
          <input name="starts_at" type="datetime-local" required defaultValue={toLocalInput(row.starts_at)} />
        </label>
        <label>
          {vi ? "Ngày kết thúc" : "Ends at"}
          <input name="ends_at" type="datetime-local" defaultValue={toLocalInput(row.ends_at)} />
        </label>
        <label>
          <input name="stackable" type="checkbox" defaultChecked={row.stackable} />
          {vi ? "Cho cộng dồn" : "Stackable"}
        </label>
        <label>
          <input name="active" type="checkbox" defaultChecked={row.active} />
          {vi ? "Đang bật" : "Active"}
        </label>
        <WaitButton type="submit" busy={busy} disabled={locked}>
          {vi ? "Lưu thay đổi" : "Save changes"}
        </WaitButton>
      </form>
      {clientError && <p role="alert">{clientError}</p>}
      {notice && <p role={notice.tone} className="notice" data-tone={notice.tone === "status" ? "success" : undefined}>{notice.text}</p>}
    </section>
  );
}

export function AdminDiscounts({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const policy = useAdminData<PolicyView>("/admin/discount-policy");
  const codes = useAdminData<CodeView[]>("/admin/discount-codes");

  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [policyNotice, setPolicyNotice] = useState<Notice | null>(null);
  const [createNotice, setCreateNotice] = useState<Notice | null>(null);
  const [rowNotices, setRowNotices] = useState<Record<string, Notice>>({});

  const [createKind, setCreateKind] = useState<DiscountKind>("percent");
  const [createKey, setCreateKey] = useState(0);
  const [search, setSearch] = useState("");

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
    } catch (e) {
      if (e instanceof RequestError && e.status === 409) {
        const reloaded = await reloadPolicy();
        setPolicyNotice({
          tone: "alert",
          text: reloaded
            ? vi
              ? "Trần giảm giá đã thay đổi bởi phiên khác. Đã tải lại bản mới nhất, vui lòng kiểm tra trước khi lưu."
              : "Discount cap changed elsewhere. Reloaded latest data; please review before saving."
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

  async function createCode(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busyKey !== null) return;
    setCreateNotice(null);
    const form = new FormData(event.currentTarget);
    const normalizedCode = String(form.get("code") ?? "").normalize("NFKC").trim().toUpperCase();
    if (!CODE_PATTERN.test(normalizedCode)) {
      setCreateNotice({
        tone: "alert",
        text: vi
          ? "Mã chỉ gồm chữ không dấu, số, dấu gạch ngang (-) hoặc gạch dưới (_), tối đa 40 ký tự."
          : "Code must be 1–40 characters using A–Z, 0–9, hyphen (-), or underscore (_).",
      });
      return;
    }

    const result = validateAndBuildPayload(form, createKind, 0, vi);
    if (result.error || !result.payload) {
      setCreateNotice({ tone: "alert", text: result.error ?? "" });
      return;
    }

    setBusyKey("create");
    try {
      await request<CodeView>(`/admin/discount-codes/${encodeURIComponent(normalizedCode)}`, {
        method: "PUT",
        body: JSON.stringify(result.payload),
      });
      setCreateNotice({
        tone: "status",
        text: vi ? `Đã tạo mã ${normalizedCode}.` : `Created code ${normalizedCode}.`,
      });
      setCreateKey((k) => k + 1);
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
    setRowNotices((prev) => {
      const next = { ...prev };
      delete next[code];
      return next;
    });
    try {
      const updated = await request<CodeView>(`/admin/discount-codes/${encodeURIComponent(code)}`, {
        method: "PUT",
        body: JSON.stringify(payload),
      });
      if (codes.data) {
        codes.setData(codes.data.map((item) => (item.code === code ? updated : item)));
      }
      setRowNotices((prev) => ({
        ...prev,
        [code]: { tone: "status", text: vi ? "Đã lưu thay đổi." : "Saved changes." },
      }));
    } catch (e) {
      if (e instanceof RequestError && e.status === 409) {
        const reloaded = await reloadCodes();
        setRowNotices((prev) => ({
          ...prev,
          [code]: {
            tone: "alert",
            text: reloaded
              ? vi
                ? "Mã này đã bị thay đổi bởi phiên khác. Đã tải lại bản mới nhất, vui lòng kiểm tra trước khi lưu."
                : "This code changed elsewhere. Reloaded latest data; please review before saving."
              : vi
                ? "Mã này đã bị thay đổi bởi phiên khác nhưng không tải lại được bản mới nhất. Vui lòng tải lại trang (F5)."
                : "This code changed elsewhere, but the latest data could not be reloaded. Please refresh the page (F5).",
          },
        }));
      } else if (e instanceof RequestError && e.status === 422) {
        setRowNotices((prev) => ({
          ...prev,
          [code]: {
            tone: "alert",
            text: vi ? "Dữ liệu không hợp lệ (kiểm tra lại giá trị hoặc ngày hiệu lực)." : "Invalid data (check value or date range).",
          },
        }));
      } else {
        setRowNotices((prev) => ({
          ...prev,
          [code]: {
            tone: "alert",
            text: vi ? "Không thể lưu thay đổi." : "Could not save changes.",
          },
        }));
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

  return (
    <>
      <h1>{vi ? "Mã giảm giá" : "Discount codes"}</h1>
      <div className="staff-panels">
        <section className="admin-panel" key={`policy:${policy.data?.revision ?? "loading"}`}>
          <h2>{vi ? "Trần giảm giá toàn cửa hàng" : "Store-wide discount cap"}</h2>
          {policy.error ? (
            <p role="alert">{vi ? "Không thể tải trần giảm giá." : "Could not load discount cap."}</p>
          ) : !policy.data ? (
            <Loading locale={locale} rows={1} />
          ) : (
            <form className="staff-actions" onSubmit={(e) => void savePolicy(e)}>
              <label>
                {vi ? "Mức trần tối đa (%)" : "Maximum cap (%)"}
                <input
                  name="cap_percent"
                  type="number"
                  required
                  step="0.01"
                  min="0"
                  max="100"
                  defaultValue={bpsToPercent(policy.data.cap_bps)}
                />
              </label>
              <WaitButton type="submit" busy={busyKey === "policy"} disabled={busyKey !== null}>
                {vi ? "Lưu trần giảm giá" : "Save cap"}
              </WaitButton>
            </form>
          )}
          {policyNotice && <p role={policyNotice.tone} className="notice" data-tone={policyNotice.tone === "status" ? "success" : undefined}>{policyNotice.text}</p>}
        </section>

        <section className="admin-panel" key={`create:${createKey}`}>
          <h2>{vi ? "Tạo mã giảm giá mới" : "Create discount code"}</h2>
          <form className="staff-actions" onSubmit={(e) => void createCode(e)}>
            <label>
              {vi ? "Mã giảm giá" : "Code"}
              <input name="code" required maxLength={40} placeholder="TORI10" />
            </label>
            <label>
              {vi ? "Loại giảm" : "Type"}
              <select
                name="kind"
                value={createKind}
                onChange={(e) => setCreateKind(e.target.value as DiscountKind)}
              >
                <option value="percent">{vi ? "Phần trăm (%)" : "Percentage (%)"}</option>
                <option value="fixed">{vi ? "Số tiền cố định (VND)" : "Fixed amount (VND)"}</option>
              </select>
            </label>
            <label>
              {createKind === "percent" ? (vi ? "Giá trị (%)" : "Value (%)") : (vi ? "Giá trị (VND)" : "Value (VND)")}
              <input
                name="value"
                type="number"
                required
                step={createKind === "percent" ? "0.01" : "1"}
                min={createKind === "percent" ? "0.01" : "1"}
                max={createKind === "percent" ? "100" : undefined}
              />
            </label>
            <label>
              {vi ? "Ngày bắt đầu" : "Starts at"}
              <input
                name="starts_at"
                type="datetime-local"
                required
                defaultValue={toLocalInput(new Date().toISOString())}
              />
            </label>
            <label>
              {vi ? "Ngày kết thúc" : "Ends at"}
              <input name="ends_at" type="datetime-local" />
            </label>
            <label>
              <input name="stackable" type="checkbox" />
              {vi ? "Cho cộng dồn" : "Stackable"}
            </label>
            <label>
              <input name="active" type="checkbox" defaultChecked />
              {vi ? "Đang bật" : "Active"}
            </label>
            <WaitButton type="submit" busy={busyKey === "create"} disabled={busyKey !== null}>
              {vi ? "Tạo mã" : "Create code"}
            </WaitButton>
          </form>
          {createNotice && <p role={createNotice.tone} className="notice" data-tone={createNotice.tone === "status" ? "success" : undefined}>{createNotice.text}</p>}
        </section>

        <section className="admin-panel">
          <h2>{vi ? "Danh sách mã giảm giá" : "Discount code list"}</h2>
          <div className="staff-actions">
            <label>
              {vi ? "Tìm theo mã" : "Search by code"}
              <input
                type="search"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder={vi ? "Nhập mã cần tìm…" : "Type code to filter…"}
              />
            </label>
            {search && (
              <Button type="button" onClick={() => setSearch("")}>
                {vi ? "Xóa lọc" : "Clear"}
              </Button>
            )}
          </div>
        </section>

        {codes.error ? (
          <p role="alert">{vi ? "Không thể tải danh sách mã giảm giá." : "Could not load discount codes."}</p>
        ) : !codes.data ? (
          !policy.data && !policy.error ? <Rows count={4} /> : <Loading locale={locale} />
        ) : !filteredCodes.length ? (
          <Nothing next={vi ? "Tạo mã mới ở trên hoặc xóa từ khóa tìm kiếm." : "Create a code above, or clear the search."}>{vi ? "Không tìm thấy mã giảm giá nào." : "No discount codes found."}</Nothing>
        ) : (
          filteredCodes.map((row) => (
            <CodeRow
              key={`${row.code}:${row.revision}`}
              row={row}
              locale={locale}
              busy={busyKey === row.code}
              locked={busyKey !== null}
              notice={rowNotices[row.code]}
              onSave={updateCode}
              onToggle={toggleCode}
            />
          ))
        )}
      </div>
    </>
  );
}
