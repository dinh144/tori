import { useRef, useState, type FormEvent } from "react";
import { Link } from "react-router";
import { formatPrice, type InspectionStatus, type Locale, type PreOwnedGrade } from "./api";
import type { Brand } from "./admin-brands-tags";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { NativeSelect, NativeSelectOption } from "./components/ui/native-select";
import { Textarea } from "./components/ui/textarea";
import { gradeLabels, inspectionParts, inspectionRatings, preOwnedFailure, warrantyLabel } from "./pre-owned-words";
import type { Category } from "./staff-categories";
import { LoadStatus, PageButtons, StoreSelect, type Store } from "./staff-desk-controls";
import { request, RequestError, useAdminData } from "./staff-request";
import { saved } from "./staff-saved";
import { Loading, Nothing, WaitButton } from "./states";
import "./bike-item.css";

export type ResaleDraft = {
  trade_in_id: string;
  store_id: number;
};

type Checks = Record<"frame" | "brakes" | "drivetrain" | "wheels" | "tyres", InspectionStatus>;
type StatusFilter = "all" | "available" | "sold" | "draft" | "archived";
type Lifecycle = "draft" | "active" | "archived";

type PreOwnedRow = {
  id: string;
  unit_code: string;
  slug: string;
  store_id: number;
  trade_in_id: string | null;
  category: string;
  brand_code: string | null;
  name_vi: string;
  name_en: string;
  description_vi: string;
  description_en: string;
  size: string;
  colour: string;
  price_vnd: number | null;
  weight_grams: number | null;
  lifecycle: Lifecycle;
  on_hand: number;
  held: number;
  available: number;
  sold: boolean;
  condition_grade: PreOwnedGrade;
  condition_vi: string;
  condition_en: string;
  inspection_checks: Checks;
  frame_serial: string | null;
  warranty_months: number;
  inspected_at: string;
  revision: number;
  product_revision: number;
  sku_revision: number;
  photo_count: number;
};

const gradeOrder: PreOwnedGrade[] = ["like_new", "good", "fair"];
const ratingOrder: InspectionStatus[] = ["excellent", "good", "fair", "replaced"];

const lifecycleLabel = (row: PreOwnedRow, vi: boolean) => {
  if (row.sold) return vi ? "Đã bán" : "Sold";
  if (row.lifecycle === "active") return row.available > 0 ? (vi ? "Đang bán (còn 1)" : "On sale (1 left)") : (vi ? "Đang giữ trong đơn" : "Reserved on an order");
  if (row.lifecycle === "draft") return vi ? "Bản nháp" : "Draft";
  return vi ? "Đã lưu trữ" : "Archived";
};

function InspectionSelects({ locale, defaults }: { locale: Locale; defaults?: Checks }) {
  return <div className="grid gap-2 sm:grid-cols-5">
    {inspectionParts.map(({ key, vi, en }) => <label key={key}>
      {locale === "vi" ? vi : en}
      <NativeSelect name={`check_${key}`} required defaultValue={defaults?.[key] ?? ""}>
        <NativeSelectOption value="" disabled>{locale === "vi" ? "Chọn kết quả" : "Choose an outcome"}</NativeSelectOption>
        {ratingOrder.map((rating) => <NativeSelectOption key={rating} value={rating}>{inspectionRatings[rating][locale]}</NativeSelectOption>)}
      </NativeSelect>
    </label>)}
  </div>;
}

function readChecks(form: FormData): Checks {
  return {
    frame: String(form.get("check_frame")) as InspectionStatus,
    brakes: String(form.get("check_brakes")) as InspectionStatus,
    drivetrain: String(form.get("check_drivetrain")) as InspectionStatus,
    wheels: String(form.get("check_wheels")) as InspectionStatus,
    tyres: String(form.get("check_tyres")) as InspectionStatus,
  };
}

export function PreOwnedDesk({ locale, admin, draft, clearDraft }: {
  locale: Locale;
  admin: boolean;
  draft?: ResaleDraft;
  clearDraft?: () => void;
}) {
  const vi = locale === "vi";
  const stores = useAdminData<Store[]>("/admin/desk-stores");
  const categories = useAdminData<Category[]>("/admin/categories");
  const brands = useAdminData<Brand[]>(admin ? "/admin/brands" : null);
  const [statusFilter, setStatusFilter] = useState<StatusFilter>("all");
  const [offset, setOffset] = useState(0);
  const [version, setVersion] = useState(0);
  const rows = useAdminData<PreOwnedRow[]>(`/admin/pre-owned?status=${statusFilter}&offset=${offset}&v=${version}`);
  const [chosenStore, setChosenStore] = useState<number>();
  const [busy, setBusy] = useState(false);
  const createKey = useRef<string | undefined>(undefined);
  const [notice, setNotice] = useState("");
  const [problem, setProblem] = useState("");
  const [editError, setEditError] = useState<{ id: string; text: string; code?: string }>();

  const storeId = draft?.store_id ?? chosenStore ?? stores.data?.[0]?.id;
  const activeCategories = categories.data?.filter((row) => !row.retired) ?? [];
  const activeBrands = brands.data?.filter((row) => !row.retired) ?? [];
  const storeLabel = (id: number) => {
    const found = stores.data?.find((item) => item.id === id);
    return found ? (vi ? found.name_vi : found.name_en) : `#${id}`;
  };

  async function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!storeId) return;
    const form = new FormData(event.currentTarget);
    const target = event.currentTarget;
    const str = (name: string) => String(form.get(name) ?? "").trim();
    const num = (name: string) => {
      const raw = str(name);
      return raw ? Number(raw) : null;
    };
    setBusy(true);
    setProblem("");
    setNotice("");
    try {
      const key = draft ? undefined : (createKey.current ??= crypto.randomUUID());
      const created = await request<PreOwnedRow>("/admin/pre-owned", {
        method: "POST",
        headers: key ? { "Idempotency-Key": key } : undefined,
        body: JSON.stringify({
          trade_in_id: draft?.trade_in_id ?? null,
          store_id: storeId,
          unit_code: str("unit_code") || null,
          category: str("category"),
          brand_code: str("brand_code") || null,
          name_vi: str("name_vi"),
          name_en: str("name_en"),
          description_vi: str("description_vi"),
          description_en: str("description_en"),
          size: str("size"),
          colour: str("colour"),
          price_vnd: admin ? num("price_vnd") : null,
          weight_grams: num("weight_grams"),
          condition_grade: str("condition_grade"),
          condition_vi: str("condition_vi"),
          condition_en: str("condition_en"),
          inspection_checks: readChecks(form),
          frame_serial: str("frame_serial") || null,
          warranty_months: Number(str("warranty_months") || "6"),
        }),
      });
      if (key) createKey.current = undefined;
      target.reset();
      clearDraft?.();
      setVersion((value) => value + 1);
      const message = vi ? `Đã tạo xe cũ mã ${created.unit_code}.` : `Created pre-owned listing ${created.unit_code}.`;
      setNotice(message);
      saved(message);
    } catch (cause) {
      setProblem(preOwnedFailure(cause instanceof RequestError ? cause.code : undefined, locale));
    } finally {
      setBusy(false);
    }
  }

  async function saveEdit(row: PreOwnedRow, event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const str = (name: string) => String(form.get(name) ?? "").trim();
    const weightRaw = str("weight_grams");
    const serialRaw = str("frame_serial");
    setBusy(true);
    setEditError(undefined);
    setNotice("");
    try {
      const updated = await request<PreOwnedRow>(`/admin/pre-owned/${row.id}`, {
        method: "PATCH",
        body: JSON.stringify({
          revision: row.revision,
          product_revision: row.product_revision,
          sku_revision: row.sku_revision,
          name_vi: str("name_vi"),
          name_en: str("name_en"),
          description_vi: str("description_vi"),
          description_en: str("description_en"),
          price_vnd: admin && str("price_vnd") ? Number(str("price_vnd")) : undefined,
          big_change: admin && form.has("big_change"),
          weight_grams: weightRaw ? Number(weightRaw) : null,
          condition_grade: str("condition_grade"),
          condition_vi: str("condition_vi"),
          condition_en: str("condition_en"),
          inspection_checks: readChecks(form),
          frame_serial: serialRaw || null,
          warranty_months: Number(str("warranty_months")),
          lifecycle: admin && str("lifecycle") !== row.lifecycle ? str("lifecycle") || undefined : undefined,
        }),
      });
      setVersion((value) => value + 1);
      const message = vi ? `Đã lưu ${updated.unit_code}.` : `Saved ${updated.unit_code}.`;
      setNotice(message);
      saved(message);
    } catch (cause) {
      const code = cause instanceof RequestError ? cause.code : undefined;
      setEditError({ id: row.id, code, text: preOwnedFailure(code, locale) });
      if (cause instanceof RequestError && cause.code === "pre_owned_changed") setVersion((value) => value + 1);
    } finally {
      setBusy(false);
    }
  }

  if (!stores.data || !categories.data) return <LoadStatus locale={locale} error={stores.error || categories.error} />;

  return <div className="staff-panels">
    <p role="status">{notice}</p>
    <section className="admin-panel" aria-labelledby="new-resale-title">
      <h2 id="new-resale-title">{vi ? "Đăng bán xe cũ đã kiểm tra" : "List an inspected pre-owned bike"}</h2>
      <p>{vi
        ? "Mỗi chiếc xe cũ chỉ bán đúng 1 chiếc với mã riêng. Thông tin và ảnh khách gửi khi thu cũ được giữ kín. Hãy tự viết tên và tình trạng xe bằng cả hai ngôn ngữ, rồi tải ảnh của cửa hàng lên trang sản phẩm sau khi tạo."
        : "Each pre-owned bike has its own code. Customer trade-in details and photos stay private. Write the public name and condition in both languages, then upload shop photos on the product page after creating the draft."}</p>
      {draft && <p className="notice" data-tone="info">
        {vi ? `Đang tạo từ yêu cầu thu cũ ${draft.trade_in_id.slice(0, 8).toUpperCase()}` : `Listing from trade-in ${draft.trade_in_id.slice(0, 8).toUpperCase()}`}{" "}
        {clearDraft && <Button type="button" variant="outline" onClick={clearDraft}>{vi ? "Tạo xe lẻ không gắn thu cũ" : "Switch to standalone entry"}</Button>}
      </p>}
      <form key={draft?.trade_in_id ?? "standalone"} className="checkout-fields" onSubmit={(event) => void create(event)}>
        <fieldset disabled={busy} className="grid gap-3">
          <div className="grid gap-3 sm:grid-cols-3">
            {stores.data.length > 1 && !draft
              ? <StoreSelect stores={stores.data} value={storeId ?? stores.data[0].id} setValue={setChosenStore} locale={locale} />
              : <p><strong>{vi ? "Cửa hàng" : "Store"}:</strong> {storeLabel(storeId ?? stores.data[0].id)}</p>}
            <label>{vi ? "Mã xe riêng (để trống để tự cấp)" : "Unique code (leave blank to auto-assign)"}
              <Input name="unit_code" maxLength={64} placeholder={vi ? "Ví dụ: TI-26-001" : "e.g. TI-26-001"} />
            </label>
            <label>{vi ? "Danh mục" : "Category"}
              <NativeSelect name="category" required defaultValue="">
                <NativeSelectOption value="" disabled>{vi ? "Chọn danh mục" : "Choose a category"}</NativeSelectOption>
                {activeCategories.map((category) => <NativeSelectOption key={category.code} value={category.code}>{vi ? category.name_vi : category.name_en}</NativeSelectOption>)}
              </NativeSelect>
            </label>
            {admin && !!activeBrands.length && <label>{vi ? "Thương hiệu (không bắt buộc)" : "Brand (optional)"}
              <NativeSelect name="brand_code" defaultValue="">
                <NativeSelectOption value="">{vi ? "Chưa gán" : "Unassigned"}</NativeSelectOption>
                {activeBrands.map((brand) => <NativeSelectOption key={brand.code} value={brand.code}>{brand.name}</NativeSelectOption>)}
              </NativeSelect>
            </label>}
          </div>

          <div className="grid gap-3 sm:grid-cols-2">
            <label>{vi ? "Tên tiếng Việt" : "Vietnamese name"}<Input name="name_vi" lang="vi" required maxLength={180} /></label>
            <label>{vi ? "Tên tiếng Anh" : "English name"}<Input name="name_en" lang="en" required maxLength={180} /></label>
            <label>{vi ? "Mô tả tiếng Việt (không bắt buộc)" : "Vietnamese description (optional)"}<Textarea name="description_vi" lang="vi" maxLength={5000} /></label>
            <label>{vi ? "Mô tả tiếng Anh (không bắt buộc)" : "English description (optional)"}<Textarea name="description_en" lang="en" maxLength={5000} /></label>
          </div>

          <div className="grid gap-3 sm:grid-cols-4">
            <label>{vi ? "Cỡ xe" : "Size"}<Input name="size" required maxLength={60} placeholder="M" /></label>
            <label>{vi ? "Màu" : "Colour"}<Input name="colour" required maxLength={60} /></label>
            {admin && <label>{vi ? "Giá bán (VND, có thể bổ sung sau)" : "Sale price (VND, can be added later)"}<Input name="price_vnd" type="number" min={1000} max={1000000000} /></label>}
            <label>{vi ? "Cân nặng (gram, để trống nếu chỉ nhận tại cửa hàng)" : "Weight (grams, blank for pickup only)"}<Input name="weight_grams" type="number" min={1} max={300000} /></label>
          </div>

          <div className="grid gap-3 sm:grid-cols-3">
            <label>{vi ? "Phân loại tình trạng" : "Condition grade"}
              <NativeSelect name="condition_grade" defaultValue="good">
                {gradeOrder.map((key) => <NativeSelectOption key={key} value={key}>{gradeLabels[key][locale]}</NativeSelectOption>)}
              </NativeSelect>
            </label>
            <label>{vi ? "Số khung (không bắt buộc)" : "Frame serial (optional)"}<Input name="frame_serial" maxLength={40} /></label>
            <label>{vi ? "Bảo hành cửa hàng (tháng, 0–36)" : "Shop warranty (months, 0–36)"}<Input name="warranty_months" type="number" min={0} max={36} defaultValue={6} required /></label>
          </div>

          <div className="grid gap-3 sm:grid-cols-2">
            <label>{vi ? "Ghi rõ tình trạng (tiếng Việt)" : "Condition details (Vietnamese)"}<Textarea name="condition_vi" lang="vi" required maxLength={1000} /></label>
            <label>{vi ? "Ghi rõ tình trạng (tiếng Anh)" : "Condition details (English)"}<Textarea name="condition_en" lang="en" required maxLength={1000} /></label>
          </div>

          <fieldset>
            <legend>{vi ? "Kết quả kiểm tra 5 hạng mục" : "5-point inspection results"}</legend>
            <InspectionSelects locale={locale} />
          </fieldset>

          <p>{vi ? "Xe được lưu dưới dạng bản nháp. Quản trị viên cần thêm ảnh, đặt giá và đăng bán." : "The bike is saved as a draft. An administrator must add a photo, set the price and publish it."}</p>
          <div>
            <WaitButton type="submit" busy={busy} error={problem} place="pre-owned-create">{vi ? "Tạo mã và lưu xe cũ" : "Create unique code & save"}</WaitButton>
          </div>
        </fieldset>
      </form>
    </section>

    <section className="admin-panel" aria-labelledby="resale-list-title">
      <div className="staff-actions">
        <h2 id="resale-list-title">{vi ? "Danh sách xe cũ bán lại" : "Pre-owned resale inventory"}</h2>
        <label>{vi ? "Trạng thái" : "Status"}
          <NativeSelect value={statusFilter} onChange={(event) => { setOffset(0); setStatusFilter(event.target.value as StatusFilter); }}>
            <NativeSelectOption value="all">{vi ? "Tất cả" : "All"}</NativeSelectOption>
            <NativeSelectOption value="available">{vi ? "Đang mở bán" : "On sale"}</NativeSelectOption>
            <NativeSelectOption value="sold">{vi ? "Đã bán" : "Sold"}</NativeSelectOption>
            <NativeSelectOption value="draft">{vi ? "Bản nháp" : "Draft"}</NativeSelectOption>
            <NativeSelectOption value="archived">{vi ? "Đã lưu trữ" : "Archived"}</NativeSelectOption>
          </NativeSelect>
        </label>
      </div>
      {rows.error ? <p role="alert">{vi ? "Không tải được danh sách xe cũ." : "Could not load pre-owned bikes."}</p>
        : !rows.data ? <Loading locale={locale} />
        : !rows.data.length ? <Nothing>{vi ? "Chưa có xe cũ nào trong nhóm này." : "No pre-owned bikes in this group."}</Nothing>
        : <div className="staff-panels">{rows.data.map((row) => <article key={`${row.id}:${row.revision}:${row.product_revision}:${row.sku_revision}`} className="bike-item">
          <p>
            <strong>{row.unit_code}</strong> · {vi ? row.name_vi : row.name_en} · {gradeLabels[row.condition_grade][locale]} · {row.price_vnd === null ? vi ? "Chưa có giá" : "No price yet" : formatPrice(row.price_vnd, locale, "VND")} · {lifecycleLabel(row, vi)}
          </p>
          <p>
            {storeLabel(row.store_id)} · {row.size} · {row.colour} · {warrantyLabel(row.warranty_months, locale)} · {vi ? `${row.photo_count} ảnh` : `${row.photo_count} photos`}
            {row.trade_in_id && <> · {vi ? "Từ thu cũ" : "From trade-in"} {row.trade_in_id.slice(0, 8).toUpperCase()}</>}
          </p>
          <p>{vi ? row.condition_vi : row.condition_en}</p>
          <p className="toolbar">
            {row.lifecycle === "active" && <Link className="link" to={`/bikes/${encodeURIComponent(row.slug)}`}>{vi ? "Xem trang bán" : "View storefront page"}</Link>}
            <Link className="link" to={`/admin/products/${encodeURIComponent(row.slug)}`}>{vi ? "Tải ảnh & quản lý sản phẩm" : "Upload photos & product settings"}</Link>
          </p>
          <details>
            <summary>{vi ? "Sửa thông tin & tình trạng" : "Edit details & condition"}</summary>
            <form className="checkout-fields mt-3" onSubmit={(event) => void saveEdit(row, event)}>
              <fieldset disabled={busy} className="grid gap-3">
                <div className="grid gap-3 sm:grid-cols-2">
                  <label>{vi ? "Tên tiếng Việt" : "Vietnamese name"}<Input name="name_vi" lang="vi" required maxLength={180} defaultValue={row.name_vi} /></label>
                  <label>{vi ? "Tên tiếng Anh" : "English name"}<Input name="name_en" lang="en" required maxLength={180} defaultValue={row.name_en} /></label>
                  <label>{vi ? "Mô tả tiếng Việt" : "Vietnamese description"}<Textarea name="description_vi" lang="vi" maxLength={5000} defaultValue={row.description_vi} /></label>
                  <label>{vi ? "Mô tả tiếng Anh" : "English description"}<Textarea name="description_en" lang="en" maxLength={5000} defaultValue={row.description_en} /></label>
                </div>
                <div className="grid gap-3 sm:grid-cols-4">
                  {admin && <label>{vi ? "Giá bán (VND)" : "Sale price (VND)"}<Input name="price_vnd" type="number" min={1000} max={1000000000} defaultValue={row.price_vnd ?? ""} /></label>}
                  <label>{vi ? "Cân nặng (gram)" : "Weight (grams)"}<Input name="weight_grams" type="number" min={1} max={300000} defaultValue={row.weight_grams ?? ""} /></label>
                  <label>{vi ? "Phân loại tình trạng" : "Condition grade"}
                    <NativeSelect name="condition_grade" defaultValue={row.condition_grade}>
                      {gradeOrder.map((key) => <NativeSelectOption key={key} value={key}>{gradeLabels[key][locale]}</NativeSelectOption>)}
                    </NativeSelect>
                  </label>
                  {admin && <label>{vi ? "Trạng thái đăng bán" : "Listing status"}
                    <NativeSelect name="lifecycle" defaultValue={row.lifecycle}>
                      <NativeSelectOption value="draft">{vi ? "Bản nháp" : "Draft"}</NativeSelectOption>
                      <NativeSelectOption value="active" disabled={row.sold}>{vi ? "Đang bán" : "On sale"}</NativeSelectOption>
                      <NativeSelectOption value="archived">{vi ? "Lưu trữ" : "Archived"}</NativeSelectOption>
                    </NativeSelect>
                  </label>}
                </div>
                {admin && editError?.id === row.id && editError.code === "big_price_change" && <label className="service-checkbox"><input type="checkbox" name="big_change" /> {vi ? "Tôi xác nhận thay đổi giá hơn 50%. Đơn đã đặt giữ nguyên giá." : "I confirm the price change of more than 50%. Existing orders keep their price."}</label>}
                <div className="grid gap-3 sm:grid-cols-2">
                  <label>{vi ? "Số khung" : "Frame serial"}<Input name="frame_serial" maxLength={40} defaultValue={row.frame_serial ?? ""} /></label>
                  <label>{vi ? "Bảo hành cửa hàng (tháng)" : "Shop warranty (months)"}<Input name="warranty_months" type="number" min={0} max={36} defaultValue={row.warranty_months} required /></label>
                  <label>{vi ? "Tình trạng (tiếng Việt)" : "Condition (Vietnamese)"}<Textarea name="condition_vi" lang="vi" required maxLength={1000} defaultValue={row.condition_vi} /></label>
                  <label>{vi ? "Tình trạng (tiếng Anh)" : "Condition (English)"}<Textarea name="condition_en" lang="en" required maxLength={1000} defaultValue={row.condition_en} /></label>
                </div>
                <InspectionSelects locale={locale} defaults={row.inspection_checks} />
                <div>
                  <WaitButton type="submit" busy={busy} error={editError?.id === row.id ? editError.text : undefined} place={`pre-owned:${row.id}`}>{vi ? "Lưu thay đổi" : "Save changes"}</WaitButton>
                </div>
              </fieldset>
            </form>
          </details>
        </article>)}</div>}
      <PageButtons locale={locale} offset={offset} go={setOffset} size={50} more={rows.data?.length === 50 && !rows.refreshing && !busy} />
    </section>
  </div>;
}
