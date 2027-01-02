import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Link, useLocation } from "react-router";
import { ShopApiError, shopRequest } from "./api";
import type { Locale } from "./api";
import { Input } from "./components/ui/input";
import { useAdminData } from "./staff-request";
import { ErrorState, WaitButton } from "./states";
import { Button } from "./components/ui/button";
import { optionText } from "./variant-choices";
import { day } from "./warranty";
import { RequestList, WarrantyDates, warrantyStates } from "./warranty-requests";
import type { Unit, WarrantyRequest } from "./warranty-requests";
import { NoNamesHint } from "./no-names-hint";
import "./bike-item.css";

type Status = WarrantyRequest["status"];
type StaffUnit = Unit & { can_record_serial: boolean; next_steps: Status[] };

const steps: Partial<Record<Status, Record<Locale, string>>> = {
  accepted: { vi: "Tiếp nhận", en: "Accept" },
  refused: { vi: "Từ chối", en: "Refuse" },
  sent_to_brand: { vi: "Đã gửi cho hãng", en: "Mark sent to the brand" },
  repaired: { vi: "Đã sửa xong", en: "Mark repaired" },
  closed: { vi: "Đóng yêu cầu", en: "Close request" },
};

const failures: Record<string, [string, string]> = {
  serial_taken: ["Số khung này đã thuộc về một xe khác cùng hãng.", "This serial already belongs to another bike of the brand."],
  reason_required: ["Hãy ghi lý do để khách biết.", "Write the reason for the customer."],
  warranty_changed: ["Yêu cầu vừa được người khác xử lý. Hãy xem lại.", "Someone else just handled this request. Check it again."],
  serial_changed: ["Số khung vừa được người khác sửa. Hãy xem lại.", "Someone else just changed this serial. Check it again."],
};

export function StaffWarranty({ path, order, locale }: { path: string; order: object; locale: Locale }) {
  const vi = locale === "vi";
  const [units, setUnits] = useState<StaffUnit[]>([]);
  const [version, setVersion] = useState(0);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [problem, setProblem] = useState("");
  const status = useRef<HTMLParagraphElement>(null);
  // The answered step and its button are gone, and this line can be a screen further up.
  useEffect(() => { if (notice && version) status.current?.focus(); }, [notice]);
  useEffect(() => {
    let active = true;
    void shopRequest<StaffUnit[]>(`${path}/warranty`).then((loaded) => { if (active) setUnits(loaded); },
      () => { if (active) setNotice(vi ? "Không tải được thông tin bảo hành." : "Could not load the warranty details."); });
    return () => { active = false; };
  }, [path, order, version, vi]);

  // From the list of open requests: the request stands far down the page of its order.
  const { hash } = useLocation();
  const request = useRef<HTMLHeadingElement>(null);
  const loaded = units.length > 0;
  useEffect(() => { if (loaded && hash === "#warranty") request.current?.focus(); }, [loaded, hash]);

  async function send(action: string, method: string, body: object) {
    setBusy(true);
    setNotice("");
    setProblem("");
    try {
      await shopRequest(`${path}${action}`, method, body);
      setNotice(vi ? "Đã lưu." : "Saved.");
    } catch (error) {
      const code = error instanceof ShopApiError ? error.code : undefined;
      const known = error instanceof ShopApiError ? failures[error.code ?? ""] ?? (error.status === 422 ? ["Hãy kiểm tra lại nội dung đã nhập.", "Check what you entered."] : undefined) : undefined;
      const text = known ? known[vi ? 0 : 1] : vi ? "Không thể xác nhận thay đổi. Hãy tải lại đơn." : "Could not confirm the change. Reload the order.";
      // The buttons can go away with the answer of a colleague.
      (code === "warranty_changed" ? setNotice : setProblem)(text);
    } finally {
      setVersion((current) => current + 1);
      setBusy(false);
    }
  }

  function saveSerial(event: FormEvent<HTMLFormElement>, unit: StaffUnit) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    void send(`/units/${unit.unit_id}/serial`, "PUT", { serial: form.get("serial"), previous: unit.serial, reason: form.get("reason") });
  }

  const bikes = units.filter((unit) => unit.can_record_serial || unit.serial);
  const claimed = units.filter((unit) => unit.requests.length);
  if (!bikes.length && !claimed.length && !notice) return null;
  return <section className="admin-panel">
    <h2>{vi ? "Số khung và bảo hành" : "Frame serial and warranty"}</h2>
    <p role="status" ref={status} tabIndex={-1}>{notice}</p>
    {bikes.map((unit) => <div key={unit.unit_id}>
      <p><strong>{unit.name}</strong> · {optionText({ size: unit.size ?? "" }, locale)} · #{unit.ordinal} · {unit.serial ?? (vi ? "chưa ghi nhận" : "not recorded")}</p>
      {unit.can_record_serial && <form key={unit.serial} className="bike-item" onSubmit={(event) => saveSerial(event, unit)}>
        <label>{vi ? "Số khung trên xe" : "Serial on the frame"}<Input name="serial" required minLength={3} maxLength={60} autoComplete="off" autoCapitalize="characters" /></label>
        {unit.serial && <>
          <label>{vi ? "Lý do sửa" : "Reason for the correction"}<Input name="reason" required maxLength={500} aria-describedby={`${unit.unit_id}-reason-hint`} /></label>
          <NoNamesHint id={`${unit.unit_id}-reason-hint`} locale={locale} />
        </>}
        <WaitButton type="submit" busy={busy} error={problem} place={`${unit.unit_id}:serial`}>{unit.serial ? vi ? "Sửa số khung" : "Correct serial" : vi ? "Lưu số khung" : "Save serial"}</WaitButton>
      </form>}
    </div>)}
    {claimed.map((unit) => <div key={unit.unit_id}>
      <h3 ref={unit === claimed.find((item) => item.next_steps.length) ? request : undefined} tabIndex={-1}>{vi ? "Yêu cầu bảo hành" : "Warranty request"} · {[unit.name, optionText({ size: unit.size ?? "" }, locale), `#${unit.ordinal}`].filter(Boolean).join(" · ")}</h3>
      <WarrantyDates unit={unit} locale={locale} />
      {!unit.terms.length && <p>{vi ? "Chưa ghi nhận điều kiện bảo hành của hãng này." : "No recorded warranty terms for this brand."}</p>}
      <RequestList requests={unit.requests} path={path} locale={locale} />
      {unit.next_steps.length > 0 && <form key={unit.requests.at(-1)?.status} className="bike-item" onSubmit={(event) => {
        event.preventDefault();
        const request = unit.requests[unit.requests.length - 1];
        const status = (event.nativeEvent as SubmitEvent).submitter?.getAttribute("value");
        const note = String(new FormData(event.currentTarget).get("note")).trim();
        void send(`/warranty-requests/${request.id}`, "POST", { previous: request.status, status, note: note || null });
      }}>
        <label>{vi ? "Lời nhắn cho khách (bắt buộc khi từ chối)" : "Message to the customer (required to refuse)"}<Input name="note" maxLength={1000} /></label>
        <div className="staff-actions">{unit.next_steps.map((step) => <WaitButton key={step} type="submit" value={step} variant={step === "refused" ? "outline" : undefined} busy={busy} error={problem} place={`${unit.unit_id}:${step}`}>{steps[step]?.[locale]}</WaitButton>)}</div>
      </form>}
    </div>)}
  </section>;
}

export function OpenWarrantyRequests({ locale, children }: { locale: Locale; children: ReactNode }) {
  const vi = locale === "vi";
  const [version, setVersion] = useState(0);
  const { data, error, refreshing } = useAdminData<{ id: string; order_id: string; name: string; status: Status; requested_at: string }[]>(
    `/admin/warranty-requests${version ? `?v=${version}` : ""}`,
  );
  return <>
    <div className="desk-orders-warranty-link" role="status">
      {!!data?.length && <a href="#open-warranty" onClick={() => document.getElementById("open-warranty")?.focus()}>
        {vi ? "Bảo hành đang mở" : "Open warranties"} · {data.length}
      </a>}
      {!data && !error && (vi ? "Đang tải yêu cầu bảo hành…" : "Loading the warranty requests…")}
    </div>
    {children}
    {refreshing || !data && !error ? <p role="status">{vi ? "Đang tải yêu cầu bảo hành…" : "Loading the warranty requests…"}</p>
      : error ? <ErrorState title={vi ? "Không tải được yêu cầu bảo hành" : "Could not load the warranty requests"}
        action={<Button variant="outline" onClick={() => setVersion((current) => current + 1)}>{vi ? "Thử lại" : "Retry"}</Button>} /> : null}
    {!!data?.length && <section className="admin-panel" aria-labelledby="open-warranty">
      <h2 id="open-warranty" tabIndex={-1}>{vi ? "Yêu cầu bảo hành đang mở" : "Open warranty requests"}</h2>
      <ul>{data.map((row) => <li key={row.id}><Link to={`/admin/orders/${row.order_id}#warranty`}>{row.name}</Link> · {warrantyStates[row.status][locale]} · {day(row.requested_at, locale)}</li>)}</ul>
    </section>}
  </>;
}
