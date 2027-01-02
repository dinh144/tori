import { useCallback, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Link } from "react-router";
import type { Locale } from "./api";
import { Button } from "./components/ui/button";
import { Checkbox } from "./components/ui/checkbox";
import { Input } from "./components/ui/input";
import { Label } from "./components/ui/label";
import { NativeSelect, NativeSelectOption } from "./components/ui/native-select";
import { request, RequestError, useAdminData } from "./staff-request";
import { ErrorState, Nothing, PageHeader, Rows, WaitButton } from "./states";
import { saved } from "./staff-saved";
import "./delivery-areas.css";

type Coverage = { store_id: number; lead_days: number; service_days: number[]; revision: number; active: boolean };
type Store = { id: number; name_vi: string; name_en: string };
type Locality = { code: string; name_vi: string | null; name_en: string | null; revision: number; active: boolean; coverage: Coverage[] };
type LocalityPage = { items: Locality[]; has_next: boolean };

const weekdays = {
  en: ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
  vi: ["Thứ 2", "Thứ 3", "Thứ 4", "Thứ 5", "Thứ 6", "Thứ 7", "Chủ nhật"],
};
const pageSize = 10;

export function localityName(row: Pick<Locality, "name_vi" | "name_en"> | undefined, locale: Locale) {
  return row?.[`name_${locale}`] ?? row?.[locale === "vi" ? "name_en" : "name_vi"] ?? (locale === "vi" ? "Khu vực chưa có tên" : "Unnamed area");
}

export function LocalityList({ locale, refresh = 0, action, detail }: {
  locale: Locale; refresh?: number; action: (row: Locality) => ReactNode; detail?: ReactNode;
}) {
  const vi = locale === "vi";
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("all");
  const [page, setPage] = useState(0);
  const [retry, setRetry] = useState(0);
  const query = new URLSearchParams({ q: search, status, offset: String(page * pageSize), limit: String(pageSize), v: String(refresh + retry) });
  const { data, error, refreshing } = useAdminData<LocalityPage>(`/admin/zones?${query}`);
  return <div className={detail ? "locality-layout locality-layout-selected" : "locality-layout"}>
    <div className="staff-actions">
      <Label className="grow">{vi ? "Tìm khu vực" : "Search areas"}<Input type="search" maxLength={128} value={search} onChange={(event) => { setSearch(event.target.value); setPage(0); }} /></Label>
      <Label>{vi ? "Trạng thái" : "Status"}<NativeSelect value={status} onChange={(event) => { setStatus(event.target.value); setPage(0); }}>
        <NativeSelectOption value="all">{vi ? "Tất cả" : "All"}</NativeSelectOption>
        <NativeSelectOption value="active">{vi ? "Đang hoạt động" : "Active"}</NativeSelectOption>
        <NativeSelectOption value="inactive">{vi ? "Đã ngừng" : "Retired"}</NativeSelectOption>
      </NativeSelect></Label>
    </div>
    <section className="admin-panel locality-list" aria-label={vi ? "Danh sách khu vực" : "Area list"}>
    {error && !refreshing ? <ErrorState title={vi ? "Không tải được khu vực" : "Could not load areas"} action={<Button variant="outline" onClick={() => setRetry((value) => value + 1)}>{vi ? "Thử lại" : "Retry"}</Button>} />
      : !data ? <><p role="status">{vi ? "Đang tải khu vực…" : "Loading areas…"}</p><Rows count={6} /></>
      : data.items.length === 0 ? <Nothing next={vi ? "Đổi từ khóa hoặc trạng thái." : "Change the search or status."}>{vi ? "Không tìm thấy khu vực." : "No matching areas."}</Nothing>
      : <ul className="locality-rows">{data.items.map((row) => <li key={row.code}>
        <div><strong>{localityName(row, locale)}</strong><span>{row.active ? (vi ? "Hoạt động" : "Active") : (vi ? "Đã ngừng" : "Retired")}</span></div>
        {action(row)}
      </li>)}</ul>}
    {(page > 0 || data?.has_next) && <div className="staff-actions">
      <Button variant="outline" disabled={page === 0} onClick={() => setPage(page - 1)}>{vi ? "Trang trước" : "Previous"}</Button>
      <span role="status">{vi ? "Trang" : "Page"} {page + 1}</span>
      <Button variant="outline" disabled={!data?.has_next} onClick={() => setPage(page + 1)}>{vi ? "Trang sau" : "Next"}</Button>
    </div>}
    </section>
    {detail && <div className="locality-detail staff-panels">{detail}</div>}
  </div>;
}

export function DeliveryAreas({ locale, role }: { locale: Locale; role: string }) {
  const vi = locale === "vi";
  const canWrite = role === "admin";
  const [editing, setEditing] = useState<Locality | "new" | null>(null);
  const [refresh, setRefresh] = useState(0);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const heading = useRef<HTMLHeadingElement>(null);
  const trigger = useRef<HTMLElement>(null);
  const [storesRetry, setStoresRetry] = useState(0);
  const focusEditor = useCallback((element: HTMLHeadingElement | null) => element?.focus(), []);
  const stores = useAdminData<Store[]>(editing && editing !== "new" ? `/stores?v=${storesRetry}` : null);
  const area = editing === "new" ? null : editing;

  function selectArea(row: Locality | "new" | null) {
    setMessage("");
    setEditing(row);
    if (!row) requestAnimationFrame(() => (trigger.current?.isConnected ? trigger.current : heading.current)?.focus());
  }

  async function save<Result>(path: string, payload: object, update: (result: Result) => void, conflict = vi ? "Dữ liệu đã thay đổi. Hãy mở lại khu vực trước khi lưu." : "Data changed. Reopen the area before saving.") {
    setBusy(true);
    setMessage("");
    try {
      update(await request<Result>(path, { method: "PUT", body: JSON.stringify(payload) }));
      setRefresh((value) => value + 1);
      saved(vi ? "Đã lưu." : "Saved.");
    } catch (error) {
      setMessage(error instanceof RequestError && error.status === 409
        ? conflict
        : (vi ? "Không lưu được thay đổi." : "Could not save changes."));
      setRefresh((value) => value + 1);
    } finally {
      setBusy(false);
    }
  }

  function saveArea(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    const code = area?.code ?? String(fields.get("code") ?? "").trim();
    void save<Locality>(`/admin/zones/${encodeURIComponent(code)}`, {
      name_vi: fields.get("name_vi"), name_en: fields.get("name_en"), revision: area?.revision ?? 0, active: fields.get("active") === "true",
    }, setEditing, area ? undefined : (vi ? "Mã khu vực đã tồn tại." : "That area code already exists."));
  }

  function saveCoverage(event: FormEvent<HTMLFormElement>, store: Store, current?: Coverage) {
    event.preventDefault();
    if (!area) return;
    const fields = new FormData(event.currentTarget);
    const days = fields.getAll("day").map(Number);
    if (!days.length) {
      setMessage(vi ? "Chọn ít nhất một ngày giao hàng." : "Select at least one delivery day.");
      return;
    }
    void save<Coverage>(`/admin/zones/${encodeURIComponent(area.code)}/${store.id}`, {
      lead_days: Number(fields.get("lead_days")), service_days: days, active: fields.get("active") === "true", revision: current?.revision ?? 0,
    }, (result) => {
      setEditing({ ...area, coverage: [...area.coverage.filter((row) => row.store_id !== store.id), result] });
    });
  }

  return <div className="staff-panels">
    <PageHeader headingRef={heading} title={vi ? "Khu vực giao hàng" : "Delivery areas"} action={!editing && canWrite && <Button onClick={() => { trigger.current = null; selectArea("new"); }}>{vi ? "Thêm khu vực" : "Add area"}</Button>} />
    <LocalityList locale={locale} refresh={refresh} action={(row) => <Button variant="outline" aria-pressed={area?.code === row.code} onClick={(event) => { trigger.current = event.currentTarget; selectArea(row); }} aria-label={`${vi ? "Mở" : "Open"} ${localityName(row, locale)}`}>{vi ? "Xem phạm vi" : "View coverage"}</Button>} detail={editing && <>
        <div className="staff-actions">
          <Button variant="outline" disabled={busy} onClick={() => selectArea(null)}>{vi ? "Về danh sách" : "Back to list"}</Button>
          {area && <Link to={`/admin/delivery-fees?${new URLSearchParams({ locality: area.code })}`}>{vi ? "Xem biểu phí" : "View delivery fees"}</Link>}
        </div>
        <section className="admin-panel min-w-0">
          <h2 tabIndex={-1} ref={focusEditor} className="wrap-break-word">{area ? (area[vi ? "name_vi" : "name_en"] ?? area.code) : (vi ? "Khu vực mới" : "New area")}</h2>
          {canWrite ? <form key={area?.revision ?? "new"} onSubmit={saveArea}>
            <fieldset disabled={busy}>
              <Label>{vi ? "Mã khu vực (không đổi)" : "Area code (permanent)"}<Input name="code" defaultValue={area?.code} readOnly={!!area} required maxLength={128} pattern={area ? undefined : "[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*"} placeholder="ha-noi" /></Label>
              <Label>{vi ? "Tên tiếng Việt" : "Vietnamese name"}<Input name="name_vi" defaultValue={area?.name_vi ?? area?.code} required maxLength={128} /></Label>
              <Label>{vi ? "Tên tiếng Anh" : "English name"}<Input name="name_en" defaultValue={area?.name_en ?? area?.code} required maxLength={128} /></Label>
              <ActiveField active={area?.active ?? true} locale={locale} />
              <WaitButton type="submit" busy={busy} error={message} place="area">{vi ? "Lưu khu vực" : "Save area"}</WaitButton>
            </fieldset>
          </form> : <p>{area?.code} · {area?.active ? (vi ? "Hoạt động" : "Active") : (vi ? "Đã ngừng" : "Retired")}</p>}
        </section>
        {area && <section aria-label={vi ? "Phạm vi theo cửa hàng" : "Store coverage"} className="staff-panels">
          <h2>{vi ? "Phạm vi theo cửa hàng" : "Store coverage"}</h2>
          {!area.active && <p>{vi ? "Khu vực đã ngừng. Khôi phục khu vực để áp dụng lịch giao hàng đang hoạt động." : "This area is retired. Restore it to use its active store calendars."}</p>}
          {stores.error && !stores.refreshing ? <ErrorState title={vi ? "Không tải được phạm vi giao hàng" : "Could not load coverage"} action={<Button variant="outline" onClick={() => setStoresRetry((value) => value + 1)}>{vi ? "Thử lại" : "Retry"}</Button>} />
            : !stores.data && <><p role="status">{vi ? "Đang tải phạm vi…" : "Loading coverage…"}</p><Rows count={2} /></>}
          {stores.data?.map((store) => {
            const current = area.coverage.find((row) => row.store_id === store.id);
            return <section className="admin-panel" key={store.id} aria-labelledby={`coverage-${store.id}`}>
              <h3 id={`coverage-${store.id}`}>{store[vi ? "name_vi" : "name_en"]}</h3>
              {canWrite ? <form key={current?.revision ?? 0} onSubmit={(event) => saveCoverage(event, store, current)}>
                <fieldset disabled={busy}>
                  <Label>{vi ? "Số ngày chuẩn bị" : "Lead time (days)"}<Input type="number" name="lead_days" min={0} max={365} required defaultValue={current?.lead_days ?? 1} /></Label>
                  <fieldset><legend>{vi ? "Ngày giao hàng" : "Delivery days"}</legend>
                    <div className="flex flex-wrap gap-x-5 gap-y-1">{weekdays[locale].map((day, index) => <Label key={day} style={{ display: "flex" }}><Checkbox aria-label={day} name="day" value={String(index)} defaultChecked={current?.service_days.includes(index) ?? true} disabled={busy} />{day}</Label>)}</div>
                  </fieldset>
                  <ActiveField active={current?.active ?? true} locale={locale} />
                  <WaitButton type="submit" busy={busy} error={message} place={`store-${store.id}`}>{current ? (vi ? "Lưu phạm vi" : "Save coverage") : (vi ? "Thêm phạm vi" : "Add coverage")}</WaitButton>
                </fieldset>
              </form> : current ? <div className="locality-coverage">
                <p>{area.active && current.active ? (vi ? "Có giao hàng" : "Delivery available") : (vi ? "Không giao hàng" : "Delivery unavailable")}</p>
                <p>{current.lead_days} {vi ? "ngày chuẩn bị" : "days lead time"} · {current.service_days.map((day) => weekdays[locale][day]).join(", ")} · {current.active ? (vi ? "Hoạt động" : "Active") : (vi ? "Đã ngừng" : "Retired")}</p></div> : <p>{vi ? "Chưa thiết lập." : "Not configured."}</p>}
            </section>;
          })}
        </section>}
      </>} />
  </div>;
}

function ActiveField({ active, locale }: { active: boolean; locale: Locale }) {
  const vi = locale === "vi";
  return <Label>{vi ? "Trạng thái" : "Status"}<NativeSelect name="active" defaultValue={String(active)}>
    <NativeSelectOption value="true">{vi ? "Hoạt động" : "Active"}</NativeSelectOption>
    <NativeSelectOption value="false">{vi ? "Đã ngừng" : "Retired"}</NativeSelectOption>
  </NativeSelect></Label>;
}
