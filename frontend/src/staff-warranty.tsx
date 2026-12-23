import { useEffect, useState, type FormEvent } from "react";
import { Link } from "react-router";
import { ShopApiError, shopRequest } from "./api";
import type { Locale } from "./api";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { useAdminData } from "./staff-request";
import { day, RequestList, WarrantyDates, warrantyStates } from "./warranty";
import type { Unit, WarrantyRequest } from "./warranty";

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
  useEffect(() => {
    let active = true;
    void shopRequest<StaffUnit[]>(`${path}/warranty`).then((loaded) => { if (active) setUnits(loaded); },
      () => { if (active) setNotice(vi ? "Không tải được thông tin bảo hành." : "Could not load the warranty details."); });
    return () => { active = false; };
  }, [path, order, version, vi]);

  async function send(action: string, method: string, body: object) {
    setBusy(true);
    setNotice("");
    try {
      await shopRequest(`${path}${action}`, method, body);
      setNotice(vi ? "Đã lưu." : "Saved.");
    } catch (error) {
      const text = error instanceof ShopApiError ? failures[error.code ?? ""] ?? (error.status === 422 ? ["Hãy kiểm tra lại nội dung đã nhập.", "Check what you entered."] : undefined) : undefined;
      setNotice(text ? text[vi ? 0 : 1] : vi ? "Không thể xác nhận thay đổi. Hãy tải lại đơn." : "Could not confirm the change. Reload the order.");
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
    <p role="status">{notice}</p>
    {bikes.map((unit) => <div key={unit.unit_id}>
      <p><strong>{unit.name}</strong> · {unit.size} · #{unit.ordinal} · {unit.serial ?? (vi ? "chưa ghi nhận" : "not recorded")}</p>
      {unit.can_record_serial && <form key={unit.serial} className="bike-item" onSubmit={(event) => saveSerial(event, unit)}>
        <label>{vi ? "Số khung trên xe" : "Serial on the frame"}<Input name="serial" required minLength={3} maxLength={60} autoComplete="off" autoCapitalize="characters" /></label>
        {unit.serial && <label>{vi ? "Lý do sửa" : "Reason for the correction"}<Input name="reason" required maxLength={500} /></label>}
        <Button type="submit" disabled={busy}>{unit.serial ? vi ? "Sửa số khung" : "Correct serial" : vi ? "Lưu số khung" : "Save serial"}</Button>
      </form>}
    </div>)}
    {claimed.map((unit) => <div key={unit.unit_id}>
      <h3>{vi ? "Yêu cầu bảo hành" : "Warranty request"} · {[unit.name, unit.size, `#${unit.ordinal}`].filter(Boolean).join(" · ")}</h3>
      <WarrantyDates unit={unit} locale={locale} />
      {!unit.terms.length && <p>{vi ? "Chưa ghi nhận điều kiện bảo hành của hãng này." : "No recorded warranty terms for this brand."}</p>}
      <RequestList requests={unit.requests} locale={locale} />
      {unit.next_steps.length > 0 && <form key={unit.requests.at(-1)?.status} className="bike-item" onSubmit={(event) => {
        event.preventDefault();
        const request = unit.requests[unit.requests.length - 1];
        const status = (event.nativeEvent as SubmitEvent).submitter?.getAttribute("value");
        const note = String(new FormData(event.currentTarget).get("note")).trim();
        void send(`/warranty-requests/${request.id}`, "POST", { previous: request.status, status, note: note || null });
      }}>
        <label>{vi ? "Lời nhắn cho khách (bắt buộc khi từ chối)" : "Message to the customer (required to refuse)"}<Input name="note" maxLength={1000} /></label>
        <div className="staff-actions">{unit.next_steps.map((step) => <Button key={step} type="submit" value={step} variant={step === "refused" ? "outline" : undefined} disabled={busy}>{steps[step]?.[locale]}</Button>)}</div>
      </form>}
    </div>)}
  </section>;
}

export function OpenWarrantyRequests({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const { data } = useAdminData<{ id: string; order_id: string; name: string; status: Status; requested_at: string }[]>("/admin/warranty-requests");
  if (!data?.length) return null;
  return <section className="admin-panel">
    <h2>{vi ? "Yêu cầu bảo hành đang mở" : "Open warranty requests"}</h2>
    <ul>{data.map((row) => <li key={row.id}><Link to={`/admin/orders/${row.order_id}`}>{row.name}</Link> · {warrantyStates[row.status][locale]} · {day(row.requested_at, locale)}</li>)}</ul>
  </section>;
}
