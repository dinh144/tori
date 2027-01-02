import type { Locale } from "./api";
import { Input } from "./components/ui/input";
import { request, useAdminData } from "./staff-request";
import { Loading, WaitButton } from "./states";
import { useState } from "react";

type Store = { id: number; name_vi: string; name_en: string; address: string | null; map_url: string | null };

export function AdminStores({ locale, editable }: { locale: Locale; editable: boolean }) {
  const vi = locale === "vi";
  const { data, error, setData } = useAdminData<Store[]>("/admin/desk-stores");
  const [busy, setBusy] = useState<number | null>(null);
  const [message, setMessage] = useState<{ storeId: number; ok: boolean; text: string } | null>(null);
  if (error) return <p role="alert">{vi ? "Không tải được cửa hàng." : "Could not load stores."}</p>;
  if (!data) return <Loading locale={locale} rows={2} />;
  const stores = data;
  async function save(store: Store, form: HTMLFormElement) {
    setBusy(store.id); setMessage(null);
    const fields = new FormData(form);
    const mapUrl = String(fields.get("map_url") ?? "").trim();
    try {
      const updated = await request<Store>(`/admin/stores/${store.id}`, { method: "PUT", body: JSON.stringify({ address: fields.get("address"), map_url: mapUrl || null }) });
      setData(stores.map((item) => item.id === updated.id ? updated : item));
      setMessage({ storeId: store.id, ok: true, text: vi ? "Đã lưu thông tin cửa hàng." : "Store information saved." });
    } catch { setMessage({ storeId: store.id, ok: false, text: vi ? "Không lưu được thông tin cửa hàng." : "Could not save store information." }); }
    finally { setBusy(null); }
  }
  return <>
    <h1>{vi ? "Thông tin cửa hàng" : "Store information"}</h1>
    <p>{vi ? "Quản trị viên có thể cập nhật địa chỉ và liên kết bản đồ. Giờ mở cửa được chỉnh ở Lịch xưởng." : "Administrators can update the address and map link. Opening hours are edited in the Workshop calendar."}</p>
    {stores.map((store) => <form className="admin-panel" key={store.id} onSubmit={(event) => { event.preventDefault(); if (editable && busy === null) void save(store, event.currentTarget); }}>
      <h2>{vi ? store.name_vi : store.name_en}</h2>
      {message?.storeId === store.id && <p role={message.ok ? "status" : "alert"}>{message.text}</p>}
      {editable ? <>
        <label>{vi ? "Địa chỉ" : "Address"}<Input name="address" defaultValue={store.address ?? ""} required maxLength={500} /></label>
        <label>{vi ? "Liên kết bản đồ" : "Map link"}<Input name="map_url" aria-describedby={`map-hint-${store.id}`} type="url" maxLength={2000} defaultValue={store.map_url ?? ""} placeholder="https://maps.google.com/..." /></label>
        <span id={`map-hint-${store.id}`} className="block text-(--muted)">{vi ? "Chỉ nhận HTTPS từ maps.app.goo.gl, maps.google.com, www.google.com/maps/ hoặc www.openstreetmap.org." : "Only HTTPS links from maps.app.goo.gl, maps.google.com, www.google.com/maps/ or www.openstreetmap.org are accepted."}</span>
        <WaitButton type="submit" busy={busy === store.id}>{vi ? "Lưu" : "Save"}</WaitButton>
      </> : <>
        <p><strong>{vi ? "Địa chỉ" : "Address"}:</strong> {store.address || (vi ? "Chưa cập nhật" : "Not set")}</p>
        {store.map_url && <p><a href={store.map_url} target="_blank" rel="noreferrer">{vi ? "Mở bản đồ" : "Open map"}</a></p>}
      </>}
    </form>)}
  </>;
}
