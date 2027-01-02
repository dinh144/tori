import { useCallback, useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router";
import type { Locale } from "./api";
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle, AlertDialogTrigger } from "./components/ui/alert-dialog";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { Label } from "./components/ui/label";
import { LocalityList, localityName } from "./delivery-areas";
import { request, RequestError, useAdminData } from "./staff-request";
import { Loading, Nothing, WaitButton } from "./states";
import { saved } from "./staff-saved";

type Band = { max_weight_grams: number; fee_vnd: number; revision: number };

export function DeliveryFees({ locale, role }: { locale: Locale; role: string }) {
  const vi = locale === "vi";
  const [search, setSearch] = useSearchParams();
  const code = search.get("locality");
  return <div className="staff-panels">
    <header>
      <h1>{vi ? "Phí giao hàng" : "Delivery fees"}</h1>
      <p>{vi ? "Quản lý phí theo khối lượng của từng khu vực." : "Manage weight-based delivery fees for each area."}</p>
    </header>
    {code ? <>
      <div className="staff-actions"><Button variant="outline" onClick={() => setSearch({})}>{vi ? "Đổi khu vực" : "Change area"}</Button><Link to="/admin/delivery-areas">{vi ? "Khu vực giao hàng" : "Delivery areas"}</Link></div>
      <WeightBands key={code} code={code} locale={locale} canWrite={role === "admin"} />
    </> : <LocalityList locale={locale} showCode={false} action={(row) => <Button variant="outline" onClick={() => setSearch({ locality: row.code })} aria-label={`${vi ? "Xem biểu phí" : "View fees for"} ${localityName(row, locale)}`}>{vi ? "Xem biểu phí" : "View fees"}</Button>} />}
  </div>;
}

function WeightBands({ code, locale, canWrite }: { code: string; locale: Locale; canWrite: boolean }) {
  const vi = locale === "vi";
  const [editing, setEditing] = useState<Band | "new" | null>(null);
  const [deleting, setDeleting] = useState<Band | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const focusPanel = useCallback((element: HTMLHeadingElement | null) => element?.focus(), []);
  const focusForm = useCallback((element: HTMLLegendElement | null) => element?.focus(), []);
  const encoded = encodeURIComponent(code);
  const path = `/zones/${encoded}/weight-bands`;
  const { data, error, setData } = useAdminData<Band[]>(path);
  const named = useAdminData<{ items: { code: string; name_vi: string | null; name_en: string | null }[] }>(`/admin/zones?q=${encoded}`);
  const place = named.data?.items.find((row) => row.code === code);
  const integer = new Intl.NumberFormat(vi ? "vi-VN" : "en-US");
  const vnd = new Intl.NumberFormat(vi ? "vi-VN" : "en-US", { currency: "VND", style: "currency" });

  async function mutate(target: string, options: RequestInit, success: string) {
    setBusy(true);
    setMessage("");
    try {
      await request(`/admin${path}/${target}`, options);
    } catch (failure) {
      const conflict = failure instanceof RequestError && failure.status === 409;
      setMessage(conflict
        ? (vi ? "Ngưỡng bị trùng, vượt khoảng liền kề hoặc đã thay đổi. Hãy kiểm tra lại biểu phí." : "The boundary overlaps a neighboring band or the list changed. Check the refreshed fees.")
        : (vi ? "Không lưu được thay đổi." : "Could not save changes."));
      if (!conflict) { setBusy(false); return; }
      success = "";
    }
    setEditing(null);
    setDeleting(null);
    try {
      setData(await request<Band[]>(path));
      if (success) saved(success);
    } catch {
      setMessage(vi ? "Không tải lại được biểu phí. Hãy tải lại trang." : "Could not reload fees. Refresh the page.");
    } finally {
      setBusy(false);
    }
  }

  const current = editing === "new" ? null : editing;
  function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    const max = Number(fields.get("max"));
    const fee = Number(fields.get("fee"));
    if (!Number.isSafeInteger(max) || !Number.isSafeInteger(fee) || max <= 0 || fee < 0) return;
    void mutate(String(current?.max_weight_grams ?? max), {
      method: "PUT", body: JSON.stringify({ revision: current?.revision ?? 0, fee_vnd: fee, new_max_weight_grams: max }),
    }, vi ? "Đã lưu biểu phí." : "Fee saved.");
  }

  return <>
    <section className="admin-panel min-w-0" aria-label={vi ? "Biểu phí theo khối lượng" : "Weight bands"}>
      <h2 tabIndex={-1} ref={focusPanel} className="wrap-break-word">{named.data || named.error ? localityName(place, locale) : vi ? "Biểu phí theo khối lượng" : "Weight bands"}</h2>
      <p>{vi ? "Các khoảng liền nhau, bắt đầu từ 1 g và tự điều chỉnh khi thay đổi ngưỡng. Đơn nặng hơn ngưỡng cuối không được giao hàng." : "Ranges start at 1 g with no gaps. Changing a boundary adjusts the adjacent range. Orders above the last boundary cannot be delivered."}</p>
      {error ? <p role="alert">{vi ? "Không tải được biểu phí." : "Could not load fees."}</p>
        : !data ? <Loading locale={locale} />
        : !data.length ? <Nothing next={canWrite ? vi ? "Thêm khoảng phí để cửa hàng giao đến đây." : "Add a weight band so the shop can deliver here." : undefined}>{vi ? "Chưa có biểu phí." : "No weight bands."}</Nothing>
        : <ul className="divide-y list-none p-0">{data.map((band, index) => {
          const range = `${integer.format((data[index - 1]?.max_weight_grams ?? 0) + 1)}–${integer.format(band.max_weight_grams)} g`;
          return <li key={band.max_weight_grams} className="flex flex-wrap items-center justify-between gap-2 py-3">
            <div><strong>{range}</strong> · {vnd.format(band.fee_vnd)}</div>
            {canWrite && Number.isSafeInteger(band.max_weight_grams) && Number.isSafeInteger(band.fee_vnd) && <div className="flex flex-wrap gap-2">
              <Button variant="outline" disabled={busy} aria-label={`${vi ? "Sửa khoảng" : "Edit band"} ${range}`} onClick={() => { setEditing(band); setMessage(""); }}>{vi ? "Sửa" : "Edit"}</Button>
              <AlertDialog open={deleting === band} onOpenChange={(open) => { setDeleting(open ? band : null); setMessage(""); }}>
                <AlertDialogTrigger render={<Button variant="outline" disabled={busy} aria-label={`${vi ? "Xóa khoảng" : "Delete band"} ${range}`} />}>{vi ? "Xóa" : "Delete"}</AlertDialogTrigger>
                <AlertDialogContent>
                  <AlertDialogHeader><AlertDialogTitle>{vi ? "Xóa khoảng phí?" : "Delete this weight band?"}</AlertDialogTitle>
                    <AlertDialogDescription>{index === data.length - 1
                      ? (vi ? "Đơn hàng trong khoảng này sẽ không còn được giao hàng." : "Orders in this weight range will no longer be eligible for delivery.")
                      : (vi ? "Khoảng kế tiếp sẽ áp dụng mức phí của nó cho các khối lượng này." : "The next band’s fee will apply to these weights.")}</AlertDialogDescription>
                  </AlertDialogHeader>
                  {message && <p role="alert">{message}</p>}
                  <AlertDialogFooter>
                    <AlertDialogCancel disabled={busy}>{vi ? "Hủy" : "Cancel"}</AlertDialogCancel>
                    <AlertDialogAction disabled={busy} onClick={() => void mutate(`${band.max_weight_grams}?revision=${band.revision}`, { method: "DELETE" }, vi ? "Đã xóa khoảng phí." : "Band deleted.")}>{vi ? "Xác nhận xóa" : "Confirm deletion"}</AlertDialogAction>
                  </AlertDialogFooter>
                </AlertDialogContent>
              </AlertDialog>
            </div>}
          </li>;
        })}</ul>}
      {message && !editing && !deleting && <p role="alert">{message}</p>}
      {data && canWrite && !editing && <Button disabled={busy} onClick={() => { setEditing("new"); setMessage(""); }}>{vi ? "Thêm khoảng phí" : "Add weight band"}</Button>}
    </section>
    {editing && <form className="admin-panel" key={current?.max_weight_grams ?? "new"} onSubmit={save}>
      <fieldset disabled={busy}>
        <legend tabIndex={-1} ref={focusForm}>{current ? (vi ? "Sửa khoảng phí" : "Edit weight band") : (vi ? "Khoảng phí mới" : "New weight band")}</legend>
        <Label>{vi ? "Khối lượng tối đa (g)" : "Maximum weight (g)"}<Input name="max" type="number" required min={1} max={Number.MAX_SAFE_INTEGER} step={1} defaultValue={current?.max_weight_grams} /></Label>
        <Label>{vi ? "Phí (VND)" : "Fee (VND)"}<Input name="fee" type="number" required min={0} max={Number.MAX_SAFE_INTEGER} step={1} defaultValue={current?.fee_vnd} /></Label>
        {message && <p role="alert">{message}</p>}
        <div className="staff-actions">
          <WaitButton type="submit" busy={busy}>{vi ? "Lưu phí" : "Save fee"}</WaitButton>
          <Button variant="outline" type="button" onClick={() => { setEditing(null); setMessage(""); }}>{vi ? "Hủy" : "Cancel"}</Button>
        </div>
      </fieldset>
    </form>}
  </>;
}
