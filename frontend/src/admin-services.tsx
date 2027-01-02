import { Fragment, useId, useState } from "react";
import type { FormEvent, ReactNode } from "react";
import { flushSync } from "react-dom";
import type { Locale } from "./api";
import { Button } from "./components/ui/button";
import { NativeSelect } from "./components/ui/native-select";
import { request, RequestError, useAdminData } from "./staff-request";
import { ErrorState, Loading, Nothing, PageHeader, WaitButton } from "./states";
import "./admin-services.css";

type RepairService = {
  code: string;
  name_en: string;
  name_vi: string;
  minutes: number;
  price_vnd: number;
  assessment: boolean;
  active: boolean;
  revision: number;
};

type ServicePayload = {
  name_en: string;
  name_vi: string;
  minutes: number;
  price_vnd: number;
  assessment: boolean;
  active: boolean;
  revision: number;
};

const SERVICE_CODE_RE = /^[a-z0-9]+(?:-[a-z0-9]+)*$/;
const MAX_PRICE_VND = 1_000_000_000;

function formatVnd(locale: Locale, value: number): string {
  return new Intl.NumberFormat(locale, {
    style: "currency",
    currency: "VND",
  }).format(value);
}

type Wrong = { field: "code" | "nameVi" | "nameEn" | "price" | "minutes"; error: string };

/** Marks the field that a message is about, so that it is read out with it. Typing there takes the message away. */
const mark = (field: Wrong["field"], wrong: Wrong["field"] | undefined, id: string, fixed: () => void) =>
  ({ name: field, ...(wrong === field && { "aria-invalid": true, "aria-describedby": id, onInput: fixed }) });

/** A labelled field with the message about it directly below. */
function Field({ name, label, wrong, error, errorId, hint, children }: {
  name: Wrong["field"]; label: string; wrong?: Wrong["field"]; error: string | null; errorId: string; hint?: string; children: ReactNode;
}) {
  return <div>
    <label>{label}{children}</label>
    {wrong === name && error ? <p id={errorId} className="notice">{error}</p> : hint && <small>{hint}</small>}
  </div>;
}

/** The field gets the focus once its message is shown, so the focus reads it, also after Enter in that same field. */
function focusWrong(form: HTMLFormElement, field: Wrong["field"], show: () => void) {
  flushSync(show);
  const input = form.elements.namedItem(field) as HTMLInputElement;
  input.blur();
  input.focus();
}

function validateServiceInput(
  vi: boolean,
  input: {
    code?: string;
    nameVi: string;
    nameEn: string;
    minutesRaw: string;
    priceRaw: string;
    assessment: boolean;
  },
): Wrong | { minutes: number; priceVnd: number; code?: string } {
  let normalizedCode: string | undefined;
  if (input.code !== undefined) {
    normalizedCode = input.code.trim().toLowerCase();
    if (
      !normalizedCode ||
      normalizedCode.length > 64 ||
      !SERVICE_CODE_RE.test(normalizedCode)
    ) {
      return {
        field: "code",
        error: vi
          ? "Mã dịch vụ chỉ gồm chữ thường, số và dấu gạch ngang (tối đa 64 ký tự)."
          : "Service code must use lowercase letters, digits, and hyphens only (max 64 characters).",
      };
    }
  }

  if (!input.nameVi.trim()) {
    return {
      field: "nameVi",
      error: vi
        ? "Vui lòng nhập tên tiếng Việt."
        : "Please enter a Vietnamese name.",
    };
  }
  if (!input.nameEn.trim()) {
    return {
      field: "nameEn",
      error: vi
        ? "Vui lòng nhập tên tiếng Anh."
        : "Please enter an English name.",
    };
  }

  const maxMinutes = input.assessment ? 120 : 240;
  const minutes = Number(input.minutesRaw);
  if (
    !input.minutesRaw.trim() ||
    !Number.isInteger(minutes) ||
    minutes < 15 ||
    minutes > maxMinutes ||
    minutes % 15 !== 0
  ) {
    return {
      field: "minutes",
      error: vi
        ? `Thời lượng phải là bội số của 15 phút (từ 15 đến ${maxMinutes} phút).`
        : `Duration must be a multiple of 15 minutes (15 to ${maxMinutes} minutes).`,
    };
  }

  const priceVnd = input.assessment ? 0 : Number(input.priceRaw);
  if (
    !input.assessment &&
    (!input.priceRaw.trim() ||
      !Number.isInteger(priceVnd) ||
      priceVnd < 0 ||
      priceVnd > MAX_PRICE_VND)
  ) {
    return {
      field: "price",
      error: vi
        ? "Giá dịch vụ phải là số nguyên từ 0 đến 1.000.000.000 VND."
        : "Price must be an integer between 0 and 1,000,000,000 VND.",
    };
  }

  return { minutes, priceVnd, code: normalizedCode };
}

function ServiceRow({
  row,
  locale,
  onSaved,
  onReload,
}: {
  row: RepairService;
  locale: Locale;
  onSaved: (updated: RepairService) => void;
  onReload: () => Promise<boolean>;
}) {
  const vi = locale === "vi";
  const [syncedRevision, setSyncedRevision] = useState(row.revision);
  const [nameVi, setNameVi] = useState(row.name_vi);
  const [nameEn, setNameEn] = useState(row.name_en);
  const [minutes, setMinutes] = useState(String(row.minutes));
  const [priceVnd, setPriceVnd] = useState(String(row.price_vnd));
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [wrong, setWrong] = useState<Wrong["field"]>();
  const fixed = () => { setWrong(undefined); setError(null); };
  const errorId = useId();
  const [status, setStatus] = useState<string | null>(null);

  if (row.revision !== syncedRevision) {
    setSyncedRevision(row.revision);
    setNameVi(row.name_vi);
    setNameEn(row.name_en);
    setMinutes(String(row.minutes));
    setPriceVnd(String(row.price_vnd));
  }

  function handleCancel() {
    setNameVi(row.name_vi);
    setNameEn(row.name_en);
    setMinutes(String(row.minutes));
    setPriceVnd(String(row.price_vnd));
    setWrong(undefined);
    setError(null);
    setStatus(null);
    setEditing(false);
  }

  async function save(
    payload: ServicePayload,
    successText: string,
  ): Promise<boolean> {
    setBusy(true);
    setWrong(undefined);
    setError(null);
    setStatus(null);
    try {
      const updated = await request<RepairService>(
        `/admin/services/${encodeURIComponent(row.code)}`,
        { method: "PUT", body: JSON.stringify(payload) },
      );
      onSaved(updated);
      setStatus(successText);
      return true;
    } catch (e) {
      if (e instanceof RequestError && e.status === 409) {
        const reloaded = await onReload();
        setError(
          reloaded
            ? vi
              ? "Dịch vụ này vừa được sửa ở nơi khác. Đã tải lại bản mới nhất, hãy kiểm tra trước khi lưu."
              : "This service changed elsewhere. Reloaded the latest version; please review before saving."
            : vi
              ? "Dịch vụ này vừa được sửa ở nơi khác và không thể tự tải lại. Vui lòng nhấn F5."
              : "This service changed elsewhere and could not reload automatically. Please refresh.",
        );
      } else {
        setError(
          vi
            ? "Không thể lưu thay đổi dịch vụ. Hãy kiểm tra lại dữ liệu."
            : "Could not save service changes. Please check your input.",
        );
      }
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const checked = validateServiceInput(vi, {
      nameVi,
      nameEn,
      minutesRaw: minutes,
      priceRaw: row.assessment ? "0" : priceVnd,
      assessment: row.assessment,
    });
    if ("error" in checked) {
      focusWrong(event.currentTarget, checked.field, () => {
        setError(checked.error);
        setStatus(null);
        setWrong(checked.field);
      });
      return;
    }
    const ok = await save(
      {
        name_vi: nameVi.trim(),
        name_en: nameEn.trim(),
        minutes: checked.minutes,
        price_vnd: checked.priceVnd,
        assessment: row.assessment,
        active: row.active,
        revision: row.revision,
      },
      vi ? "Đã lưu thay đổi dịch vụ." : "Service changes saved.",
    );
    if (ok) setEditing(false);
  }

  async function handleToggleActive() {
    const nextActive = !row.active;
    await save(
      {
        name_vi: row.name_vi,
        name_en: row.name_en,
        minutes: row.minutes,
        price_vnd: row.price_vnd,
        assessment: row.assessment,
        active: nextActive,
        revision: row.revision,
      },
      nextActive
        ? vi
          ? "Đã bật lại dịch vụ."
          : "Service reactivated."
        : vi
          ? "Đã tắt dịch vụ (khách không đặt mới được, lịch cũ vẫn giữ nguyên)."
          : "Service deactivated (new bookings blocked; past bookings unchanged).",
    );
  }

  return (
    <Fragment>
      <tr data-service-row={row.code}>
        <td data-label={vi ? "Mã dịch vụ" : "Code"}>
          <div>
            <strong>{row.code}</strong>
            {row.assessment && (
              <div className="service-table-sub">
                {vi ? "Lịch hẹn miễn phí (0 VND)" : "Free visit (0 VND)"}
              </div>
            )}
          </div>
        </td>
        <td data-label={vi ? "Tên dịch vụ" : "Service name"}>
          <div>
            <div className="service-table-name" lang="vi">{row.name_vi}</div>
            <div className="service-table-sub" lang="en">{row.name_en}</div>
          </div>
        </td>
        <td className="is-num" data-label={vi ? "Giá (VND)" : "Price (VND)"}>
          {formatVnd(locale, row.price_vnd)}
        </td>
        <td className="is-num" data-label={vi ? "Thời lượng" : "Duration"}>
          {row.minutes} {vi ? "phút" : "min"}
        </td>
        <td data-label={vi ? "Trạng thái" : "Status"}>
          <span className="service-badge" data-active={row.active}>
            {row.active
              ? vi
                ? "Đang mở"
                : "Active"
              : vi
                ? "Đã tắt"
                : "Inactive"}
          </span>
        </td>
        <td className="is-actions">
          <div className="service-table-action-group">
            <Button
              type="button"
              variant="outline"
              disabled={busy}
              onClick={() => {
                if (editing) {
                  handleCancel();
                } else {
                  setError(null);
                  setStatus(null);
                  setEditing(true);
                }
              }}
            >
              {editing ? (vi ? "Đóng" : "Close") : vi ? "Sửa" : "Edit"}
            </Button>
            <Button
              type="button"
              variant="ghost"
              disabled={busy}
              onClick={handleToggleActive}
            >
              {row.active
                ? vi
                  ? "Tắt dịch vụ"
                  : "Deactivate"
                : vi
                  ? "Bật lại dịch vụ"
                  : "Reactivate"}
            </Button>
          </div>
        </td>
      </tr>

      {!editing && (error || status) && (
        <tr data-service-notice={row.code}>
          <td colSpan={6} className="service-table-notice-cell">
            {error && (
              <p role="alert" className="notice">
                {error}
              </p>
            )}
            {status && (
              <p role="status" className="notice" data-tone="success">
                {status}
              </p>
            )}
          </td>
        </tr>
      )}

      {editing && (
        <tr data-service-edit={row.code}>
          <td colSpan={6} className="service-table-edit-cell">
            <form onSubmit={handleSubmit} noValidate>
              <div className="service-fields">
                <Field name="nameVi" label={vi ? "Tên tiếng Việt" : "Vietnamese name"} wrong={wrong} error={error} errorId={errorId}>
                  <input
                    type="text"
                    {...mark("nameVi", wrong, errorId, fixed)}
                    value={nameVi}
                    onChange={(e) => setNameVi(e.target.value)}
                    required
                  />
                </Field>
                <Field name="nameEn" label={vi ? "Tên tiếng Anh" : "English name"} wrong={wrong} error={error} errorId={errorId}>
                  <input
                    type="text"
                    {...mark("nameEn", wrong, errorId, fixed)}
                    value={nameEn}
                    onChange={(e) => setNameEn(e.target.value)}
                    required
                  />
                </Field>
                <Field name="price" label={vi ? "Giá (VND)" : "Price (VND)"} wrong={wrong} error={error} errorId={errorId}>
                  <input
                    type="number"
                    min={0}
                    step={1000}
                    {...mark("price", wrong, errorId, fixed)}
                    value={row.assessment ? "0" : priceVnd}
                    disabled={row.assessment}
                    onChange={(e) => setPriceVnd(e.target.value)}
                    required
                  />
                </Field>
                <Field name="minutes" label={vi ? "Thời lượng (phút)" : "Duration (minutes)"} wrong={wrong} error={error} errorId={errorId}>
                  <input
                    type="number"
                    min={15}
                    max={row.assessment ? 120 : 240}
                    step={15}
                    {...mark("minutes", wrong, errorId, fixed)}
                    value={minutes}
                    onChange={(e) => setMinutes(e.target.value)}
                    required
                  />
                </Field>
              </div>

              {error && !wrong && (
                <p role="alert" className="notice">
                  {error}
                </p>
              )}
              {status && (
                <p role="status" className="notice" data-tone="success">
                  {status}
                </p>
              )}

              <div className="staff-actions">
                <WaitButton type="submit" busy={busy}>
                  {vi ? "Lưu thay đổi" : "Save changes"}
                </WaitButton>
                <Button
                  type="button"
                  variant="outline"
                  disabled={busy}
                  onClick={handleCancel}
                >
                  {vi ? "Hủy" : "Cancel"}
                </Button>
              </div>
            </form>
          </td>
        </tr>
      )}
    </Fragment>
  );
}

export function AdminServices({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const { data, setData, error: loadError } = useAdminData<RepairService[]>(
    "/admin/services",
  );
  const [code, setCode] = useState("");
  const [nameVi, setNameVi] = useState("");
  const [nameEn, setNameEn] = useState("");
  const [priceVnd, setPriceVnd] = useState("200000");
  const [minutes, setMinutes] = useState("45");
  const [active, setActive] = useState(true);
  const [adding, setAdding] = useState(false);
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);
  const [wrong, setWrong] = useState<Wrong["field"]>();
  const fixed = () => { setWrong(undefined); setCreateError(null); };
  const errorId = useId();
  const [createStatus, setCreateStatus] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState<"all" | "active" | "inactive">("all");

  function showForm(next: boolean) {
    flushSync(() => {
      setAdding(next);
      setWrong(undefined);
      setCreateError(null);
      if (next) setCreateStatus(null);
    });
    document.getElementById(next ? "service-code" : "service-add")?.focus();
  }

  async function reloadServices(): Promise<boolean> {
    try {
      const fresh = await request<RepairService[]>("/admin/services");
      setData(fresh);
      return true;
    } catch {
      return false;
    }
  }

  function upsertRow(saved: RepairService) {
    const current = data ?? [];
    const exists = current.some((item) => item.code === saved.code);
    const next = exists
      ? current.map((item) => (item.code === saved.code ? saved : item))
      : [...current, saved];
    setData([...next].sort((a, b) => a.code.localeCompare(b.code)));
  }

  async function handleCreate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const checked = validateServiceInput(vi, {
      code,
      nameVi,
      nameEn,
      minutesRaw: minutes,
      priceRaw: priceVnd,
      assessment: false,
    });
    if ("error" in checked) {
      focusWrong(event.currentTarget, checked.field, () => {
        setCreateError(checked.error);
        setCreateStatus(null);
        setWrong(checked.field);
      });
      return;
    }

    const serviceCode = checked.code!;
    setCreating(true);
    setWrong(undefined);
    setCreateError(null);
    setCreateStatus(null);
    try {
      const created = await request<RepairService>(
        `/admin/services/${encodeURIComponent(serviceCode)}`,
        {
          method: "PUT",
          body: JSON.stringify({
            name_vi: nameVi.trim(),
            name_en: nameEn.trim(),
            minutes: checked.minutes,
            price_vnd: checked.priceVnd,
            assessment: false,
            active,
            revision: 0,
          }),
        },
      );
      upsertRow(created);
      setCode("");
      setNameVi("");
      setNameEn("");
      setCreateStatus(
        vi
          ? `Đã tạo dịch vụ "${created.code}".`
          : `Created service "${created.code}".`,
      );
      showForm(false);
    } catch (e) {
      if (e instanceof RequestError && e.status === 409) {
        const reloaded = await reloadServices();
        setCreateError(
          reloaded
            ? vi
              ? "Mã dịch vụ này đã tồn tại. Đã tải lại danh sách mới nhất."
              : "This service code already exists. Reloaded the latest list."
            : vi
              ? "Mã dịch vụ này đã tồn tại. Vui lòng nhấn F5 để tải lại."
              : "This service code already exists. Please refresh the page.",
        );
      } else {
        setCreateError(
          vi
            ? "Không thể tạo dịch vụ mới. Hãy kiểm tra lại dữ liệu."
            : "Could not create service. Please check your input.",
        );
      }
    } finally {
      setCreating(false);
    }
  }

  const title = vi ? "Dịch vụ xưởng" : "Workshop services";
  if (loadError) {
    return <>
      <PageHeader title={title} />
      <ErrorState
        title={vi ? "Không thể tải danh sách dịch vụ xưởng." : "Could not load workshop services."}
        action={<Button type="button" variant="outline" onClick={() => void reloadServices()}>{vi ? "Thử lại" : "Retry"}</Button>}
      />
    </>;
  }
  if (!data) {
    return <><PageHeader title={title} /><Loading locale={locale} /></>;
  }

  const query = search.trim().toLowerCase();
  const visible = data.filter((row) => {
    if (filter === "active" && !row.active) return false;
    if (filter === "inactive" && row.active) return false;
    if (!query) return true;
    return (
      row.code.toLowerCase().includes(query) ||
      row.name_vi.toLowerCase().includes(query) ||
      row.name_en.toLowerCase().includes(query)
    );
  });

  return (
    <div className="staff-panels service-panels">
      <PageHeader title={title} action={!adding && <Button id="service-add" type="button" onClick={() => showForm(true)}>{vi ? "Thêm dịch vụ" : "Add service"}</Button>} />

      {adding && <form className="admin-panel" onSubmit={handleCreate} noValidate>
        <div className="service-form-head">
          <h2>{vi ? "Thêm dịch vụ mới" : "Add new service"}</h2>
          <Button type="button" variant="ghost" disabled={creating} onClick={() => showForm(false)}>{vi ? "Đóng" : "Close"}</Button>
        </div>
        <div className="service-fields">
          <Field name="code" label={vi ? "Mã dịch vụ" : "Service code"} wrong={wrong} error={createError} errorId={errorId} hint={vi ? "Chữ thường không dấu, số và dấu gạch ngang, tối đa 64 ký tự." : "Up to 64 lowercase letters, digits and hyphens."}>
            <input
              type="text"
              id="service-code"
              placeholder="brake-tune"
              {...mark("code", wrong, errorId, fixed)}
              value={code}
              onChange={(e) => setCode(e.target.value)}
              required
            />
          </Field>
          <Field name="nameVi" label={vi ? "Tên tiếng Việt" : "Vietnamese name"} wrong={wrong} error={createError} errorId={errorId}>
            <input
              type="text"
              {...mark("nameVi", wrong, errorId, fixed)}
              value={nameVi}
              onChange={(e) => setNameVi(e.target.value)}
              required
            />
          </Field>
          <Field name="nameEn" label={vi ? "Tên tiếng Anh" : "English name"} wrong={wrong} error={createError} errorId={errorId}>
            <input
              type="text"
              {...mark("nameEn", wrong, errorId, fixed)}
              value={nameEn}
              onChange={(e) => setNameEn(e.target.value)}
              required
            />
          </Field>
          <Field name="price" label={vi ? "Giá (VND)" : "Price (VND)"} wrong={wrong} error={createError} errorId={errorId}>
            <input
              type="number"
              min={0}
              step={1000}
              {...mark("price", wrong, errorId, fixed)}
              value={priceVnd}
              onChange={(e) => setPriceVnd(e.target.value)}
              required
            />
          </Field>
          <Field name="minutes" label={vi ? "Thời lượng (phút)" : "Duration (minutes)"} wrong={wrong} error={createError} errorId={errorId}>
            <input
              type="number"
              min={15}
              max={240}
              step={15}
              {...mark("minutes", wrong, errorId, fixed)}
              value={minutes}
              onChange={(e) => setMinutes(e.target.value)}
              required
            />
          </Field>
          <label className="service-open">
            <input
              type="checkbox"
              checked={active}
              onChange={(e) => setActive(e.target.checked)}
            />
            <span>{vi ? "Mở đặt ngay" : "Active immediately"}</span>
          </label>
        </div>

        {createError && !wrong && (
          <p role="alert" className="notice">
            {createError}
          </p>
        )}
        <div className="staff-actions">
          <WaitButton type="submit" busy={creating}>
            {vi ? "Tạo dịch vụ" : "Create service"}
          </WaitButton>
        </div>
      </form>}

      {createStatus && (
        <p role="status" className="notice" data-tone="success">
          {createStatus}
        </p>
      )}

      <section className="admin-panel">
        <h2>{vi ? "Danh sách dịch vụ" : "Service list"}</h2>
        <div className="staff-actions">
          <label>
            {vi ? "Tìm kiếm" : "Search"}
            <input
              type="search"
              placeholder={
                vi ? "Mã hoặc tên dịch vụ..." : "Code or service name..."
              }
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </label>
          <label>
            {vi ? "Trạng thái" : "Status"}
            <NativeSelect
              value={filter}
              onChange={(e) =>
                setFilter(e.target.value as "all" | "active" | "inactive")
              }
            >
              <option value="all">{vi ? "Tất cả" : "All"}</option>
              <option value="active">{vi ? "Đang mở" : "Active"}</option>
              <option value="inactive">{vi ? "Đã tắt" : "Inactive"}</option>
            </NativeSelect>
          </label>
        </div>

        {visible.length === 0 ? (
          <Nothing>
            {vi ? "Không có dịch vụ phù hợp." : "No matching workshop services."}
          </Nothing>
        ) : (
          <div className="service-table-wrap">
            <table className="service-table">
              <thead>
                <tr>
                  <th>{vi ? "Mã dịch vụ" : "Code"}</th>
                  <th>{vi ? "Tên dịch vụ" : "Service name"}</th>
                  <th className="is-num">{vi ? "Giá (VND)" : "Price (VND)"}</th>
                  <th className="is-num">{vi ? "Thời lượng" : "Duration"}</th>
                  <th>{vi ? "Trạng thái" : "Status"}</th>
                  <th className="is-actions">{vi ? "Thao tác" : "Actions"}</th>
                </tr>
              </thead>
              <tbody>
                {visible.map((row) => (
                  <ServiceRow
                    key={row.code}
                    row={row}
                    locale={locale}
                    onSaved={upsertRow}
                    onReload={reloadServices}
                  />
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}