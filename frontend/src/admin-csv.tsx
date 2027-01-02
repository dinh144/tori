import { useState, type FormEvent } from "react";
import type { Locale } from "./api";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { NativeSelect, NativeSelectOption } from "./components/ui/native-select";
import { useAdminData } from "./staff-request";
import { PageHeader, WaitButton } from "./states";
import { saved } from "./staff-saved";
import "./admin-csv.css";

type Import = "stock" | "weights";
type Review = {
  rows: number;
  changes: { row: number; sku: string; store: string | null; lot: string | null; before: string | null; after: string | null }[];
  errors: { row: number; code: string; expected?: string[]; missing?: string[] }[];
  fingerprint: string | null;
};
type Store = { id: number; name_en: string; name_vi: string };

const exports = [
  { name: "products", vi: "Sản phẩm và SKU", en: "Products and SKUs" },
  { name: "stock", vi: "Tồn kho", en: "Stock" },
  { name: "orders", vi: "Đơn hàng", en: "Orders", dates: { vi: "Lọc theo ngày đặt hàng.", en: "Filters by the day the order was placed." } },
  { name: "workshop-days", vi: "Ngày làm việc của xưởng", en: "Workshop days", dates: { vi: "Lọc theo ngày làm việc của xưởng.", en: "Filters by the workshop day." } },
  { name: "pickup-slots", vi: "Khung giờ nhận hàng", en: "Pickup slots", dates: { vi: "Lọc theo ngày nhận hàng.", en: "Filters by the pickup day." } },
] satisfies { name: string; vi: string; en: string; dates?: { vi: string; en: string } }[];

const errors: Record<string, [string, string]> = {
  invalid_columns: ["Cột không đúng với mẫu CSV.", "Columns do not match the CSV format."],
  too_many_rows: ["Tệp có quá 1.000 dòng dữ liệu.", "The file has more than 1,000 data rows."],
  invalid_key: ["Mã cửa hàng, SKU hoặc mã lô không hợp lệ.", "Invalid store, SKU or lot."],
  invalid_number: ["Số lượng, khối lượng hoặc phiên bản không hợp lệ.", "Invalid count, weight or revision."],
  weight_required: ["SKU này đang có khối lượng. Không được để trống.", "This SKU has a weight. Do not leave it empty."],
  duplicate_row: ["Mục này bị trùng.", "This item is duplicated."],
  invalid_csv: ["Không đọc được CSV UTF-8.", "Could not read UTF-8 CSV."],
  no_rows: ["Tệp không có dữ liệu.", "The file has no data rows."],
  unknown_sku: ["SKU không tồn tại.", "The SKU does not exist."],
  unknown_stock: ["Không tìm thấy lô tồn kho tại cửa hàng.", "This stock lot does not exist at the store."],
  stock_below_held: ["Tồn kho không thể thấp hơn số lượng đang giữ.", "Stock cannot be lower than the held quantity."],
  pre_owned_single_unit: ["Mỗi mã xe cũ chỉ có một chiếc tại cửa hàng đã kiểm tra xe.", "Each pre-owned code allows only one bike at the store that inspected it."],
  pre_owned_return_required: ["Chỉ có thể nhập lại xe đã bán sau khi hoàn tất quy trình trả hàng.", "A sold bike can go back into stock only through the return process."],
  row_changed: ["Dữ liệu đã thay đổi. Hãy xuất tệp mới.", "This item changed. Export a new file."],
  revision_exhausted: ["Không thể tăng phiên bản của mục này.", "This item cannot take a new revision."],
};

export function AdminCsv({ locale, canImport }: { locale: Locale; canImport: boolean }) {
  const vi = locale === "vi";
  const { data: stores } = useAdminData<Store[]>("/admin/desk-stores");
  const [store, setStore] = useState("");
  const [chosen, setChosen] = useState("");
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [kind, setKind] = useState<Import>("stock");
  const [file, setFile] = useState<File>();
  const [review, setReview] = useState<Review>();
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const action = vi ? "Tải CSV" : "Download CSV";
  const dataset = exports.find((row) => row.name === chosen);
  const dates = dataset?.dates;
  const invalidDates = !!(dates && start && end && start > end);
  const query = new URLSearchParams();
  if (store) query.set("store_id", store);
  if (dates && start) query.set("start", start);
  if (dates && end) query.set("end", end);

  async function submit(phase: "preview" | "apply") {
    if (!file || busy || (phase === "apply" && !review?.fingerprint)) return;
    setBusy(true);
    setMessage("");
    try {
      const headers = new Headers({ "Content-Type": "text/csv", Accept: "application/json" });
      if (phase === "apply" && review?.fingerprint) headers.set("X-Tori-Preview", review.fingerprint);
      const response = await fetch(`/api/admin/csv/import/${kind}/${phase}`, { method: "POST", headers, body: file });
      if (!response.ok) {
        setReview(undefined);
        if (response.status === 413) setMessage(vi ? "Tệp vượt quá 256 KiB." : "The file exceeds 256 KiB.");
        else if (response.status === 409) setMessage(vi ? "Tệp đã thay đổi. Hãy xem trước lại." : "The file changed. Preview it again.");
        else setMessage(vi ? "Không thể xử lý tệp CSV." : "Could not process the CSV file.");
        return;
      }
      const result = await response.json() as Review;
      if (phase === "apply" && !result.errors.length) {
        setReview(undefined);
        saved(vi ? `Đã lưu ${result.changes.length} thay đổi.` : `Saved ${result.changes.length} changes.`);
      } else {
        setReview(result);
      }
    } catch {
      setReview(undefined);
      setMessage(vi ? "Không thể xử lý tệp CSV." : "Could not process the CSV file.");
    } finally {
      setBusy(false);
    }
  }

  function preview(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void submit("preview");
  }

  return <section className="staff-list">
    <PageHeader title={canImport ? vi ? "Dữ liệu CSV" : "CSV data" : vi ? "Xuất dữ liệu CSV" : "Export CSV"} />
    {canImport && <h2>{vi ? "Xuất dữ liệu" : "Export data"}</h2>}
    <div className="admin-panel csv-export">
      <div className="csv-export-row">
        <label>{vi ? "Dữ liệu cần xuất" : "Data to export"}<NativeSelect value={chosen} onChange={(event) => setChosen(event.target.value)}>
          <NativeSelectOption value="" disabled>{vi ? "Chọn dữ liệu cần xuất" : "Choose data to export"}</NativeSelectOption>
          {exports.map((row) => <NativeSelectOption value={row.name} key={row.name}>{row[locale]}</NativeSelectOption>)}
        </NativeSelect></label>
        {canImport && !!stores?.length && <label>{vi ? "Cửa hàng" : "Store"}<NativeSelect value={store} onChange={(event) => setStore(event.target.value)}>
          <NativeSelectOption value="">{vi ? "Tất cả cửa hàng" : "All stores"}</NativeSelectOption>
          {stores.map((location) => <NativeSelectOption value={location.id} key={location.id}>{vi ? location.name_vi : location.name_en}</NativeSelectOption>)}
        </NativeSelect></label>}
        {dates && <>
          <label>{vi ? "Từ ngày" : "From"}<Input type="date" value={start} onChange={(event) => setStart(event.target.value)} /></label>
          <label>{vi ? "Đến ngày" : "To"}<Input type="date" value={end} min={start || undefined} aria-invalid={invalidDates || undefined} aria-describedby={invalidDates ? "csv-dates csv-dates-wrong" : "csv-dates"} onChange={(event) => setEnd(event.target.value)} /></label>
        </>}
        {dataset && !invalidDates
          ? <a className="button inverse" href={`/api/admin/csv/export/${dataset.name}?${query}`} download aria-label={`${action}: ${dataset[locale]}`}
              onClick={() => saved(vi ? "Đang mở tệp tải xuống…" : "Starting download…")}>{action}</a>
          : <Button disabled>{action}</Button>}
      </div>
      {dates && <p id="csv-dates">{dates[locale]} {vi ? "Để trống để lấy mọi ngày." : "Leave empty for every day."}</p>}
      {invalidDates && <p role="alert" id="csv-dates-wrong">{vi ? "Ngày kết thúc không được trước ngày bắt đầu." : "End date cannot precede start date."}</p>}
    </div>
    {canImport && <>
      <h2>{vi ? "Nhập dữ liệu" : "Import data"}</h2>
      <p>{vi ? "Xuất tệp trước. Chỉ sửa số lượng tồn kho hoặc khối lượng SKU. Giữ nguyên mã và phiên bản. Giới hạn 1.000 dòng hoặc 256 KiB mỗi tệp." : "Export a file first. Edit only stock counts or SKU weights; leave identifiers and revisions unchanged. Each file is limited to 1,000 rows or 256 KiB."}</p>
      <form onSubmit={preview} className="staff-actions">
        <label>{vi ? "Loại dữ liệu" : "Data type"}<NativeSelect disabled={busy} value={kind} onChange={(event) => {
          setKind(event.target.value === "weights" ? "weights" : "stock"); setReview(undefined); setMessage("");
        }}>
          <NativeSelectOption value="stock">{vi ? "Số lượng tồn kho" : "Stock counts"}</NativeSelectOption>
          <NativeSelectOption value="weights">{vi ? "Khối lượng SKU (gam)" : "SKU weights (grams)"}</NativeSelectOption>
        </NativeSelect></label>
        <label>{vi ? "Tệp CSV" : "CSV file"}<Input type="file" accept=".csv,text/csv" disabled={busy} onChange={(event) => {
          setFile(event.target.files?.[0]); setReview(undefined); setMessage("");
        }} required /></label>
        <WaitButton type="submit" busy={busy} disabled={!file}>{vi ? "Xem trước" : "Preview"}</WaitButton>
      </form>
      {message && <p role="alert">{message}</p>}
      {review && <div className="staff-list">
        <p role="status">{vi ? `${review.rows} dòng · ${review.changes.length} thay đổi · ${review.errors.length} lỗi` : `${review.rows} rows · ${review.changes.length} changes · ${review.errors.length} errors`}</p>
        {review.errors.length > 0 && <ul>{review.errors.map((error) => <li key={`${error.row}-${error.code}`}>
          {vi ? "Dòng" : "Row"} {error.row}: {errors[error.code]?.[vi ? 0 : 1] ?? (vi ? "Dữ liệu không hợp lệ." : "Invalid data.")}
          {error.expected && ` ${vi ? "Cần đúng các cột" : "Expected columns"}: ${error.expected.join(", ")}.`}
          {!!error.missing?.length && ` ${vi ? "Còn thiếu" : "Missing"}: ${error.missing.join(", ")}.`}
        </li>)}</ul>}
        {review.changes.length > 0 && <ul>{review.changes.map((change) => <li key={change.row}>
          {vi ? "Dòng" : "Row"} {change.row}: {[change.store, change.sku, change.lot].filter(Boolean).join(" / ")}: {change.before ?? "–"} → {change.after ?? "–"}
        </li>)}</ul>}
        {review.fingerprint && review.changes.length > 0 && <WaitButton type="button" busy={busy} onClick={() => void submit("apply")}>{vi ? "Lưu toàn bộ thay đổi" : "Apply all changes"}</WaitButton>}
      </div>}
    </>}
  </section>;
}
