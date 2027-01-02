import { Support } from "./support";
import { StaffDeletions } from "./staff-deletions";
import { StaffReturns } from "./staff-returns";
import { AdminJournalEditor } from "./admin-journal-editor";
import { AdminJournalList } from "./admin-journal-list";
import { AdminJournalPreview } from "./admin-journal-preview";
import { Suspense, useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import type { FormEvent, ReactNode } from "react";
import { Link, Navigate, Route, Routes, useLocation, useParams } from "react-router";
import { BirdControls } from "./bird-controls";
import { CircleUserRound } from "lucide-react";
import { Popover, PopoverContent, PopoverTitle, PopoverTrigger } from "./components/ui/popover";
import { BrandLink } from "./bird-mark";
import { DeliveryAreas } from "./delivery-areas";
import { DeliveryFees } from "./delivery-fees";
import type { Locale, MakerNote } from "./api";
import { SidebarProvider } from "./components/ui/sidebar";
import { AdminNav } from "./admin-nav";
import { AdminCsv } from "./admin-csv";
import { lazyPage, PageBoundary, PartBoundary } from "./lazy-page";
import { AdminRewards } from "./admin-rewards";
import { useChat } from "./chat";
import { DeskApp } from "./desk-app";
import { clearDraft } from "./checkout-draft";
import { clearRecentlyViewed } from "./recently-viewed";
import { StaffOrder, StaffOrders } from "./staff-orders";
import { AllReviews, ReviewDesk } from "./review-desk";
import { StaffCategories, type Category } from "./staff-categories";
import { lifecycles, StaffProduct } from "./staff-product";
import { StaffProductPhotos } from "./staff-product-photos";
import { Button } from "./components/ui/button";
import { pendingTwoStepSignOut, TwoStepPrompt, type SignInProfile, type SignInResult } from "./two-step";
import { Input } from "./components/ui/input";
import { Toaster } from "./components/ui/toast";
import { NativeSelect, NativeSelectOption } from "./components/ui/native-select";
import { StaffPickupQueue } from "./staff-pickup-queue";
import { StaffCalendar, StaffStock, StaffUsers } from "./staff-operations";
import type { Brand, Tag } from "./admin-brands-tags";
import { AdminDiscounts } from "./admin-discounts";
import { AdminServices } from "./admin-services";
import { DraftButton } from "./staff-draft";
import { request, RequestError, useAdminData } from "./staff-request";
import { day } from "./warranty";
import { workRefused } from "./staff-repair";
import { TradeInDesk } from "./trade-in";
import { Table, TableBody, TableCaption, TableCell, TableHead, TableHeader, TableRow } from "./components/ui/table";
import { ErrorState, Loading, NavCount, Nothing, PageHeader, Rows, WaitButton } from "./states";
import { kinds } from "./staff-desk-controls";
import "./staff-desk.css";
import "./admin.css";
import "./staff-products.css";
import "./admin-access.css";

// Loaded when opened: every staff page carries the rest of this file.
const AssessmentDesk = lazyPage(async () => (await import("./workshop")).AssessmentDesk);
const StaffAudit = lazyPage(async () => (await import("./staff-audit")).StaffAudit);
const StaffKnowledge = lazyPage(async () => (await import("./staff-knowledge")).StaffKnowledge);
const AdminProductNew = lazyPage(async () => (await import("./admin-products")).AdminProductNew);
const ProductSale = lazyPage(async () => (await import("./admin-products")).ProductSale);
const AdminCommunity = lazyPage(async () => (await import("./admin-community")).AdminCommunity);
const AdminBuilds = lazyPage(async () => (await import("./admin-builds")).AdminBuilds);
const AdminRides = lazyPage(async () => (await import("./admin-rides")).AdminRides);
const AdminLaunch = lazyPage(async () => (await import("./admin-launch")).AdminLaunch);
const AdminPointOffers = lazyPage(async () => (await import("./admin-point-offers")).AdminPointOffers);
const AdminPrices = lazyPage(async () => (await import("./admin-prices")).AdminPrices);
const CounterReceipt = lazyPage(async () => (await import("./counter-receipt")).CounterReceipt);
const CounterSales = lazyPage(async () => (await import("./counter")).CounterSales);
const StaffRefunds = lazyPage(async () => (await import("./staff-refunds")).StaffRefunds);
const StaffReconciliation = lazyPage(async () => (await import("./staff-reconciliation")).StaffReconciliation);
const StaffWorkshopReport = lazyPage(async () => (await import("./staff-workshop-report")).StaffWorkshopReport);
const AdminOverview = lazyPage(async () => (await import("./admin-overview")).AdminOverview);
const StaffRevenue = lazyPage(async () => (await import("./staff-revenue")).StaffRevenue);
const StaffMailFailures = lazyPage(async () => (await import("./staff-mail-failures")).StaffMailFailures);
const StaffForecast = lazyPage(async () => (await import("./staff-forecast")).StaffForecast);
const AdminBrandsTags = lazyPage(async () => (await import("./admin-brands-tags")).AdminBrandsTags);
const AdminSizeRules = lazyPage(async () => (await import("./admin-size-rules")).AdminSizeRules);
const AdminHotspots = lazyPage(async () => (await import("./admin-hotspots")).AdminHotspots);
const AdminFitEvidence = lazyPage(async () => (await import("./admin-fit-evidence")).AdminFitEvidence);

type Profile = SignInProfile;
type Card = { slug: string; name: string; kind: string; category: string; published: boolean; lifecycle: string };
type Translation = { name: string; description: string };
type Product = Omit<Card, "name"> & {
  revision: number;
  brand_code?: string | null;
  tags?: string[];
  provenance: { id?: string; pre_owned?: boolean; price?: { vnd: number; source: { accessed_on: string } } | null; official_logo?: object | null };
  translations: Partial<Record<Locale, Translation>>;
  box_contents?: MakerNote | null;
  assembly?: MakerNote | null;
  stock: { sku: string; store: string; available: number }[];
};

function ProductList({ locale, role }: { locale: Locale; role: string }) {
  const vi = locale === "vi";
  const [kind, setKind] = useState("");
  const [category, setCategory] = useState("");
  const [search, setSearch] = useState("");
  const [offset, setOffset] = useState(0);
  const categoryList = useAdminData<Category[]>("/admin/categories");
  const query = new URLSearchParams({ locale, limit: "31", offset: String(offset), ...(kind ? { kind } : {}), ...(category ? { category } : {}), ...(search ? { search } : {}) });
  const [version, setVersion] = useState(0);
  const { data, error, refreshing } = useAdminData<Card[]>(`/admin/products?${query}&v=${version}`);
  const { data: suggestions } = useAdminData<{ orders: number; demo_orders: number }>("/admin/suggestions");
  const searchField = useRef<HTMLInputElement>(null);
  const { state } = useLocation();
  return <>
    <PageHeader title={vi ? "Sản phẩm" : "Products"} action={role === "admin" && <Button render={<Link to="/admin/products/new" />}>{vi ? "Thêm sản phẩm" : "Add a product"}</Button>} />
    <div className="admin-panel product-filters">
    <label>{vi ? "Tìm theo tên hoặc mã" : "Search name or code"}<Input ref={searchField} type="search" autoFocus={!!state?.findProduct} value={search} maxLength={180} onChange={(event) => { setSearch(event.target.value); setOffset(0); }} /></label>
    <label>{vi ? "Nhóm sản phẩm" : "Product group"}<NativeSelect value={kind} onChange={(event) => { setKind(event.target.value); setOffset(0); }}>
      <option value="">{vi ? "Tất cả" : "All"}</option>
      {Object.entries(kinds).map(([value, labels]) => <option key={value} value={value}>{labels[vi ? 0 : 1]}</option>)}
    </NativeSelect></label>
    <label>{vi ? "Danh mục" : "Category"}<NativeSelect value={category} onChange={(event) => { setCategory(event.target.value); setOffset(0); }}>
      <option value="">{vi ? "Tất cả" : "All"}</option>
      {categoryList.data?.map((row) => <option key={row.code} value={row.code}>{row[vi ? "name_vi" : "name_en"]}</option>)}
    </NativeSelect></label>
    </div>
    {error ? <ErrorState title={vi ? "Không tải được danh sách sản phẩm" : "Could not load products"}
        action={<Button variant="outline" loading={refreshing} onClick={() => setVersion(version + 1)}>{vi ? "Thử lại" : "Retry"}</Button>} />
      : data ? data.length ? <ul className="admin-product-list product-rows">{data.slice(0, 30).map((product) => <li key={product.slug}>
        <Link to={`/admin/products/${encodeURIComponent(product.slug)}`}>
          <strong>{product.name}</strong>
          <span>{lifecycles[product.published ? "active" : product.lifecycle === "archived" ? "archived" : "draft"][vi ? 0 : 1]}</span>
        </Link>
      </li>)}</ul> : <Nothing next={(kind || category || search) && <Button variant="outline" onClick={() => {
        setKind(""); setCategory(""); setSearch(""); setOffset(0);
        searchField.current?.focus();
      }}>{vi ? "Xóa bộ lọc" : "Clear filters"}</Button>}>{vi ? "Không tìm thấy sản phẩm" : "No matching products"}</Nothing>
      : <Loading locale={locale} rows={8} />}
    {!error && (!data || offset > 0 || data.length > 30) && <div className="mb-3 flex flex-wrap gap-2">
      <Button type="button" variant="outline" disabled={offset === 0} onClick={() => setOffset(offset - 30)}>{vi ? "Trang trước" : "Previous"}</Button>
      <Button type="button" variant="outline" disabled={!data || data.length <= 30} onClick={() => setOffset(offset + 30)}>{vi ? "Trang sau" : "Next"}</Button>
    </div>}
    {!!suggestions?.demo_orders && <p className="desk-data-note" role="note">{vi
      ? `Gợi ý mua kèm dựa trên ${suggestions.orders} đơn${role === "staff" ? " tại cửa hàng" : ""}, gồm ${suggestions.demo_orders} đơn mẫu.`
      : `Add-on suggestions use ${suggestions.orders} ${role === "staff" ? "store " : ""}orders, including ${suggestions.demo_orders} demo orders.`}</p>}
  </>;
}

const emptyTranslation = { name: "", description: "" };

function ProductEditor({ locale, role }: { locale: Locale; role: string }) {
  const { slug = "" } = useParams();
  const vi = locale === "vi";
  const path = `/admin/products/${encodeURIComponent(slug)}?locale=${locale}`;
  const [version, setVersion] = useState(0);
  const { data, setData, error, status, refreshing } = useAdminData<Product>(`${path}&v=${version}`);
  const categoryList = useAdminData<Category[]>("/admin/categories");
  const [saveStatus, setSaveStatus] = useState<"idle" | "saving" | "saved" | "conflict" | "review" | "category" | "error" | "no_photo" | "not_ready" | "brand_retired" | "maker_source" | "maker_source_future">("idle");
  const [retiredBrand, setRetiredBrand] = useState("");
  const details = useRef<HTMLFormElement>(null);
  const [latest, setLatest] = useState<Product>();
  const rebased = useRef<FormData | undefined>(undefined);

  useLayoutEffect(() => {
    const changes = rebased.current;
    if (!changes || !details.current) return;
    for (const field of details.current.elements) {
      if (field instanceof HTMLInputElement || field instanceof HTMLTextAreaElement || field instanceof HTMLSelectElement) {
        if (!changes.has(field.name)) continue;
        if (field instanceof HTMLInputElement && field.type === "checkbox") {
          field.checked = changes.getAll(field.name).includes(field.value);
        } else {
          field.value = String(changes.get(field.name));
        }
      }
    }
    rebased.current = undefined;
  }, [data?.revision]);

  function keepEdits() {
    const form = details.current;
    if (!form || !latest) return;
    const typed = new FormData(form);
    const baseline = form.cloneNode(true) as HTMLFormElement;
    baseline.reset();
    const original = new FormData(baseline);
    const changes = new FormData();
    for (const name of new Set([...original.keys(), ...typed.keys()])) {
      const value = typed.getAll(name);
      if (JSON.stringify(value) !== JSON.stringify(original.getAll(name))) {
        for (const entry of value.length ? value : [""]) changes.append(name, entry);
      }
    }
    rebased.current = changes;
    setData(latest);
    setLatest(undefined);
    setSaveStatus("review");
  }
  // Publishing without a photo is asked about first; this keeps which button was pressed.
  const [asking, setAsking] = useState<{ publish: boolean }>();
  const readonly = role !== "admin";
  const shopToday = new Date().toLocaleDateString("en-CA", { timeZone: "Asia/Ho_Chi_Minh" });
  const brandList = useAdminData<Brand[]>(readonly ? null : "/admin/brands");
  const tagList = useAdminData<Tag[]>(readonly ? null : "/admin/tags");
  const messages = {
    saved: vi ? "Đã lưu." : "Saved.",
    conflict: vi ? "Sản phẩm đã thay đổi. Nội dung bạn nhập vẫn còn." : "The product changed. Your edits are still here.",
    review: vi ? "Đã lấy bản mới và giữ phần bạn sửa. Hãy kiểm tra trước khi lưu." : "The latest version is loaded with your edits. Review it before saving.",
    category: vi ? "Hãy chọn danh mục còn dùng trong nhóm này." : "Choose an active category in this group.",
    error: vi ? "Không lưu được thay đổi." : "Could not save changes.",
    maker_source: vi ? "Với mỗi ghi chú, hãy nhập nội dung, liên kết của hãng và ngày tra cứu." : "For each note, enter text, the maker’s link, and the date you checked it.",
    maker_source_future: vi ? "Ngày tra cứu không được sau ngày hôm nay." : "The date checked cannot be after today.",
    no_photo: vi ? "Chưa đăng bán: sản phẩm chưa có ảnh." : "Not published: there is no photo yet.",
    not_ready: vi ? "Chưa đăng bán được. Xem mục còn thiếu ở đầu trang." : "It cannot be published yet. See what is missing at the top of the page.",
    brand_retired: vi ? `Thương hiệu ${retiredBrand} vừa ngừng dùng. Hãy chọn thương hiệu khác.` : `The brand ${retiredBrand} was just retired. Choose another one.`,
  };

  async function save(publish: boolean, withoutPhoto = false) {
    if (!data || !details.current || saveStatus === "saving" || saveStatus === "conflict") return;
    setSaveStatus("saving");
    const form = new FormData(details.current);
    function translation(language: Locale) {
      return { name: form.get(`${language}-name`), description: form.get(`${language}-description`) };
    }
    const rawBrand = String(form.get("brand_code") ?? "").trim();
    const extra: Record<string, unknown> = {};
    if (data.kind === "bike") {
      for (const key of ["box_contents", "assembly"] as const) {
        const read = (field: keyof MakerNote) => String(form.get(`${key}-${field}`) ?? "").trim();
        const note = { vi: read("vi"), en: read("en"), source_url: read("source_url"), accessed_on: read("accessed_on") };
        if (!Object.values(note).some(Boolean)) { extra[key] = null; continue; }
        if (!(note.vi || note.en) || !/^https?:\/\//i.test(note.source_url) || !note.accessed_on) {
          setSaveStatus("maker_source");
          return;
        }
        extra[key] = note;
      }
    }
    if (brandList.data) extra.brand_code = rawBrand || null;
    if (tagList.data) extra.tags = form.getAll("tags").map(String);
    try {
      const updated = await request<Product>(path, {
        method: "PATCH",
        body: JSON.stringify({
          revision: data.revision,
          vi: translation("vi"),
          en: translation("en"),
          category: form.get("category"),
          lifecycle: publish ? "active" : form.get("lifecycle"),
          without_photo: withoutPhoto,
          ...extra,
        }),
      });
      setData(updated);
      setSaveStatus("saved");
    } catch (e) {
      const code = e instanceof RequestError ? e.code : undefined;
      if (code === "no_photo" && !data.provenance.pre_owned) setAsking({ publish });
      if (code === "brand_retired") setRetiredBrand(brandList.data?.find((row) => row.code === rawBrand)?.name ?? rawBrand);
      if (code === "product_changed") {
        const current = await request<Product>(path).catch(() => undefined);
        setLatest(current);
        setSaveStatus(current ? "conflict" : "error");
      } else {
        setSaveStatus(code === "category_retired" || code === "category_kind_mismatch" ? "category"
          : code === "no_photo" || code === "not_ready" || code === "brand_retired" || code === "maker_source_future" ? code : "error");
      }
    }
  }

  /** A new or archived SKU changes the stock list; the form beside it keeps what was typed. */
  async function readStock() {
    const now = await request<Product>(path).catch(() => undefined);
    if (data && now) setData({ ...data, stock: now.stock });
  }

  // No answer or a fault of the server can be asked again; any other refusal means the link leads nowhere.
  if (error) return !status || status >= 500 || status === 429
    ? <>
      <Link className="back-link" to="/admin/products">← {vi ? "Sản phẩm" : "Products"}</Link>
      <ErrorState title={vi ? "Không tải được sản phẩm" : "Could not load product"}
        action={<Button variant="outline" loading={refreshing} onClick={() => setVersion(version + 1)}>{vi ? "Thử lại" : "Retry"}</Button>} />
    </>
    : <PageHeader title={vi ? "Không mở được sản phẩm" : "Product unavailable"} description={vi ? "Kiểm tra tên hoặc mã sản phẩm." : "Check the product name or code."}
      action={<Button render={<Link to="/admin/products" state={{ findProduct: true }} />}>{vi ? "Tìm sản phẩm" : "Find product"}</Button>} />;

  return <>
    <Link className="back-link" to="/admin/products">← {vi ? "Sản phẩm" : "Products"}</Link>
    {!data ? <Loading locale={locale} />
      : readonly ? <StaffProduct locale={locale} product={data} category={categoryList.data?.find((row) => row.code === data.category)?.[vi ? "name_vi" : "name_en"] ?? data.category} />
      : <>
        <h1>{data.translations[locale]?.name ?? data.slug}</h1>
        <div className="catalog-badges">
          <Link className="back-link" to={`/admin/products/${encodeURIComponent(slug)}/photos`}>{vi ? "Ảnh sản phẩm" : "Product photos"} ↗</Link>
          {data.kind === "bike" && <>
            <Link className="back-link" to={`/admin/size-rules?bike=${encodeURIComponent(slug)}`}>{vi ? "Quy tắc chọn cỡ" : "Size rules"} ↗</Link>
            <Link className="back-link" to={`/admin/hotspots?bike=${encodeURIComponent(slug)}`}>{vi ? "Điểm bấm 3D" : "3D hotspots"} ↗</Link>
          </>}
        </div>
        <PartBoundary message={vi ? "Không tải được phần mã hàng và giá. Hãy tải lại trang." : "The SKUs and prices could not load. Reload the page."}><Suspense fallback={<Loading locale={locale} rows={3} />}>
          <ProductSale key={slug} locale={locale} product={data} form="product-details" busy={saveStatus === "saving"} error={saveStatus === "saving" || saveStatus === "idle" || saveStatus === "saved" || saveStatus === "review" ? undefined : messages[saveStatus]}
            noPhoto={!!asking} answerNoPhoto={(publish) => { setAsking(undefined); if (publish && asking) void save(asking.publish, true); }} onStock={() => void readStock()} />
        </Suspense></PartBoundary>
        <div className="admin-editor">
          <form ref={details} id="product-details" className="admin-panel" key={`${slug}:${data.revision}`} onSubmit={(event) => {
            event.preventDefault();
            void save((event.nativeEvent as SubmitEvent).submitter?.getAttribute("name") === "publish");
          }}>
            <h2>{vi ? "Nội dung" : "Product details"}</h2>
            <label>{vi ? "Danh mục" : "Category"}<NativeSelect name="category" defaultValue={data.category} disabled={saveStatus === "saving"}>
              <option value={data.category}>{categoryList.data?.find((row) => row.code === data.category)?.[vi ? "name_vi" : "name_en"] ?? data.category}</option>
              {categoryList.data?.filter((row) => !row.retired && row.code !== data.category && (!row.kinds.length || row.kinds.includes(data.kind))).map((row) => <option key={row.code} value={row.code}>{row[vi ? "name_vi" : "name_en"]}</option>)}
            </NativeSelect></label>
            {brandList.data && <label>{vi ? "Thương hiệu" : "Brand"}<NativeSelect name="brand_code" defaultValue={data.brand_code ?? ""} disabled={saveStatus === "saving"}>
              <option value="">{vi ? "Chưa gán" : "Unassigned"}</option>
              {data.brand_code && !brandList.data.some((row) => !row.retired && row.code === data.brand_code) && (
                <option value={data.brand_code}>
                  {brandList.data.find((row) => row.code === data.brand_code)?.name ?? data.brand_code}
                </option>
              )}
              {brandList.data.filter((row) => !row.retired).map((row) => <option key={row.code} value={row.code}>{row.name}</option>)}
            </NativeSelect></label>}
            {tagList.data && tagList.data.length > 0 && <fieldset disabled={saveStatus === "saving"}>
              <legend>{vi ? "Nhãn sản phẩm" : "Product tags"}</legend>
              <div className="catalog-badges">
                {tagList.data.filter((row) => !row.retired || data.tags?.includes(row.code)).map((row) => (
                  <label className="catalog-check" key={row.code}>
                    <input type="checkbox" name="tags" value={row.code} defaultChecked={data.tags?.includes(row.code) ?? false} />
                    <span>{row[vi ? "name_vi" : "name_en"]}{row.retired ? (vi ? " (ngừng dùng)" : " (retired)") : ""}</span>
                  </label>
                ))}
              </div>
            </fieldset>}
            <label>{vi ? "Trạng thái" : "Status"}<select name="lifecycle" defaultValue={data.lifecycle} disabled={saveStatus === "saving"}>
              <option value="draft">{vi ? "Bản nháp" : "Draft"}</option>
              <option value="active">{vi ? "Đã đăng" : "Published"}</option>
              <option value="archived">{vi ? "Đã lưu trữ" : "Archived"}</option>
            </select></label>
            {data.provenance.id && <p>
              {data.provenance.price
                ? `${new Intl.NumberFormat(locale, { style: "currency", currency: "VND" }).format(data.provenance.price.vnd)} · ${day(data.provenance.price.source.accessed_on, locale)}`
                : vi ? "Giá chưa xác minh" : "Price unverified"}
              {data.provenance.official_logo === null && (vi ? " · Logo chưa xác minh" : " · Logo unverified")}
            </p>}
            {(["vi", "en"] as const).map((language) => {
              const value = data.translations[language] ?? emptyTranslation;
              return <fieldset key={language} lang={language} disabled={saveStatus === "saving"}>
                <legend>{language === "vi" ? "Tiếng Việt" : "English"}</legend>
                <label><span lang={locale}>{vi ? "Tên" : "Name"}</span><input name={`${language}-name`} defaultValue={value.name} required maxLength={180} /></label>
                <label><span lang={locale}>{vi ? "Mô tả" : "Description"}</span><textarea name={`${language}-description`} defaultValue={value.description} maxLength={5000} /></label>
              </fieldset>;
            })}
            <DraftButton<{ vi: string; en: string; left_out: number }> locale={locale} disabled={saveStatus === "saving"} path={`/admin/products/${encodeURIComponent(slug)}/description-draft`}
              label={vi ? "Soạn nháp mô tả" : "Draft the descriptions"} use={(draft) => {
                const undo = (["vi", "en"] as const).map((language) => {
                  const box = details.current?.elements.namedItem(`${language}-description`) as HTMLTextAreaElement;
                  const before = box.value;
                  box.value = draft[language];
                  return () => { box.value = before; };
                });
                return () => undo.forEach((back) => back());
              }} />
            {data.kind === "bike" && <>
              <p>{vi ? "Chỉ dùng trang hoặc tài liệu của hãng cho đúng mẫu xe. Chưa rõ thì để trống." : "Use only the maker’s page or manual for this model. Leave unknown details blank."}</p>
              {(["box_contents", "assembly"] as const).map((key) => <fieldset key={key}>
                <legend>{key === "box_contents" ? (vi ? "Trong hộp có gì" : "Box contents") : (vi ? "Lắp ráp" : "Assembly")}</legend>
                <label>{vi ? "Nội dung tiếng Việt" : "Vietnamese text"}<textarea name={`${key}-vi`} lang="vi" defaultValue={data[key]?.vi} maxLength={5000} /></label>
                <label>{vi ? "Nội dung tiếng Anh" : "English text"}<textarea name={`${key}-en`} lang="en" defaultValue={data[key]?.en} maxLength={5000} /></label>
                <label>{vi ? "Liên kết của hãng" : "Maker’s link"}<input name={`${key}-source_url`} type="url" defaultValue={data[key]?.source_url} maxLength={2083} /></label>
                <label>{vi ? "Ngày tra cứu" : "Date checked"}<input name={`${key}-accessed_on`} type="date" max={shopToday} defaultValue={data[key]?.accessed_on} /></label>
              </fieldset>)}
            </>}
            {latest?.slug === slug && <section className="notice wrap-anywhere">
              <h3>{vi ? "Nội dung đang lưu" : "Currently saved details"}</h3>
              {(["vi", "en"] as const).map((language) => <div key={language} lang={language}>
                <strong>{latest.translations[language]?.name}</strong>
                <p className="whitespace-pre-wrap">{latest.translations[language]?.description}</p>
              </div>)}
              <Button type="button" variant="outline" onClick={keepEdits}>{vi ? "Dùng bản mới và giữ phần tôi sửa" : "Use latest version and keep my edits"}</Button>
            </section>}
            <WaitButton type="submit" busy={saveStatus === "saving"} disabled={saveStatus === "conflict"}>{vi ? "Lưu thay đổi" : "Save changes"}</WaitButton>
            {saveStatus !== "idle" && saveStatus !== "saving" && <p role={saveStatus === "saved" || saveStatus === "review" ? "status" : "alert"} className="notice" data-tone={saveStatus === "saved" ? "success" : undefined}>{messages[saveStatus]}</p>}
          </form>
          <section className="admin-panel admin-stock">
            <h2>{vi ? "Tồn kho" : "Stock"}</h2>
            {data.stock.length ? <ul>{data.stock.map(({ sku, store, available }) =>
              <li key={`${sku}:${store}`}><div><strong>{store}</strong><small>{sku}</small></div><span>{available}</span></li>
            )}</ul> : <p>{vi ? "Chưa có tồn kho." : "No inventory recorded."}</p>}
          </section>
        </div>
        <ReviewDesk key={slug} slug={slug} locale={locale} />
      </>}
  </>;
}

type AssistantSetting = { enabled: boolean; daily_nanodollars: number | null; monthly_nanodollars: number | null };
type AssistantReport = {
  today_nanodollars: number; month_nanodollars: number; helpful: number; unhelpful: number; corrected: number;
  turns: { id: string; at: string; mode: string; reason: string | null; tools: string[]; stops: string[]; milliseconds: number; nanodollars: number; helpful: boolean | null; corrections: string[] }[];
};

// What the assistant's log records for a turn: why it fell back, what it looked up and how each call to the model ended.
const logWords: Record<string, [string, string]> = {
  disabled: ["đang tắt", "switched off"], bot_paused: ["đang tắt", "switched off"], budget: ["hết mức chi", "spending cap reached"], turn_limit: ["hết lượt trong ngày", "daily turns used up"],
  address_limit: ["mạng này hỏi quá nhiều", "too many from this network"], no_model: ["chưa cài khóa AI", "no AI key set"], timeout: ["quá thời gian", "took too long"],
  unavailable: ["AI không trả lời", "AI unavailable"], session_required: ["phiên đã hết hạn", "session ended"],
  search_products: ["tìm sản phẩm", "product search"], get_products: ["đọc sản phẩm", "product details"], read_answers: ["đọc câu trả lời có sẵn", "shop answers"],
  check_part_fit: ["kiểm tra độ vừa", "fit check"], get_my_orders: ["xem đơn của khách", "customer's orders"], propose_cart_item: ["đề xuất vào giỏ", "cart proposal"], handover_to_staff: ["chuyển nhân viên", "hand over to staff"],
  suggest_service: ["gợi ý dịch vụ xưởng", "workshop suggestion"],
  draft_reply: ["soạn nháp trả lời", "reply draft"], draft_description: ["soạn nháp mô tả", "description draft"], summarise_reviews: ["tóm tắt đánh giá", "review summary"], unfounded: ["không khớp dữ liệu", "not backed by data"], promised: ["chỉ có lời hứa thay cửa hàng", "only promises"],
  tool_use: ["gọi công cụ", "used a tool"], end_turn: ["trả lời xong", "finished"], max_tokens: ["quá dài", "too long"], refusal: ["từ chối", "refused"], none: ["không rõ", "unknown"],
};
const logWord = (code: string, locale: Locale) => logWords[code]?.[locale === "vi" ? 0 : 1] ?? code.replaceAll("_", " ");

function AssistantSettings({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const { data, error, setData } = useAdminData<AssistantSetting>("/admin/assistant");
  const { data: report, error: reportError } = useAdminData<AssistantReport>("/admin/assistant/turns");
  const [saving, setSaving] = useState(false);
  const [failed, setFailed] = useState(false);
  const decimal = (value: number, digits: number) => new Intl.NumberFormat(vi ? "vi-VN" : "en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits }).format(value);
  const usd = (nanodollars: number) => `US$${decimal(nanodollars / 1e9, 4)}`;
  const corrections: Record<string, string> = vi
    ? { price: "giá", stock: "tồn kho", size: "cỡ", offer: "ưu đãi", warranty: "bảo hành", product: "sản phẩm lạ", length: "quá dài", rule: "quy định", delivery: "cách nhận hàng", colour: "màu", parts: "trang bị, thông số", contact: "liên hệ/liên kết", measure: "số đo", promise: "hứa quá quyền", language: "ngôn ngữ" }
    : { price: "price", stock: "stock", size: "size", offer: "offer", warranty: "warranty", product: "unknown product", length: "too long", rule: "shop rule", delivery: "delivery", colour: "colour", parts: "parts and specs", contact: "contact or link", measure: "measure", promise: "promise", language: "language" };
  const modes: Record<string, string> = vi
    ? { model: "AI trả lời", handover: "Chuyển nhân viên", fallback: "Dự phòng", stopped: "Khách dừng" }
    : { model: "AI answer", handover: "Sent to staff", fallback: "Fallback", stopped: "Visitor stopped" };

  const capText = (name: string, value?: number | null) => `${name}: ${value == null ? vi ? "không giới hạn" : "no cap" : `US$${decimal(value / 1e9, 2)}`}`;
  const [saved, setSaved] = useState<Partial<AssistantSetting>>();

  async function save(change: Partial<AssistantSetting>) {
    if (saving) return;
    setSaving(true);
    setFailed(false);
    setSaved(undefined);
    try {
      setData(await request("/admin/assistant", { method: "PATCH", body: JSON.stringify(change) }));
      setSaved(change);
    } catch {
      setFailed(true);
    } finally {
      setSaving(false);
    }
  }

  return <section className="admin-panel">
    <h1>{vi ? "Trợ lý AI" : "AI assistant"}</h1>
    <p>{vi ? "Tắt AI sẽ dừng lượt mới. Bộ lọc xe và hỗ trợ của nhân viên vẫn hoạt động." : "Turning off AI blocks new AI turns. The bike filter and staff chat stay available."}</p>
    {data && <>
      <button type="button" role="switch" aria-checked={data.enabled} disabled={saving} onClick={() => void save({ enabled: !data.enabled })}>
        {vi ? "Cho phép trợ lý AI" : "Enable AI assistant"}
      </button>
      <form onSubmit={(event) => {
        event.preventDefault();
        const values = new FormData(event.currentTarget);
        const cap = (name: string) => values.get(name) ? Math.round(Number(values.get(name)) * 100) * 1e7 : null;
        void save({ daily_nanodollars: cap("daily"), monthly_nanodollars: cap("monthly") });
      }}>
        <label>{vi ? "Mức chi tối đa mỗi ngày (US$)" : "Daily spending cap (US$)"}
          <Input name="daily" type="number" min="0" max="100" step="0.01" defaultValue={data.daily_nanodollars === null ? "" : data.daily_nanodollars / 1e9} /></label>
        <label>{vi ? "Mức chi tối đa mỗi tháng (US$)" : "Monthly spending cap (US$)"}
          <Input name="monthly" type="number" min="0" max="100" step="0.01" defaultValue={data.monthly_nanodollars === null ? "" : data.monthly_nanodollars / 1e9} /></label>
        <small className="mb-2 block">{vi ? "Để trống là không giới hạn." : "Leave empty for no cap."}</small>
        <WaitButton type="submit" busy={saving}>{vi ? "Lưu mức chi" : "Save caps"}</WaitButton>
        {saved && "monthly_nanodollars" in saved && <p role="status">{vi ? "Đã lưu mức chi." : "Caps saved."} {capText(vi ? "Mỗi ngày" : "Per day", saved.daily_nanodollars)}, {capText(vi ? "mỗi tháng" : "per month", saved.monthly_nanodollars)}.</p>}
      </form>
    </>}
    {!data && !error && <Loading locale={locale} />}
    {(error || failed) && <p role="alert">{vi ? "Không thể lưu hoặc tải cài đặt." : "Could not load or save the setting."}</p>}
    {reportError && <p role="alert">{vi ? "Không thể tải nhật ký AI." : "Could not load the AI log."}</p>}
    {!report && !reportError && (!data && !error ? <Rows count={4} /> : <Loading locale={locale} />)}
    {report && <>
      <p>{vi ? "Hôm nay" : "Today"} {usd(report.today_nanodollars)} · {vi ? "Tháng này" : "This month"} {usd(report.month_nanodollars)} · {vi ? "Hữu ích" : "Helpful"} {report.helpful} · {vi ? "Chưa hữu ích" : "Not helpful"} {report.unhelpful} · {vi ? "Có câu bị thay" : "Corrected answers"} {report.corrected}</p>
      <Table>
        <TableCaption>{vi ? "50 lượt gần nhất, không lưu nội dung chat trong bảng này" : "Latest 50 turns; this table holds no chat text"}</TableCaption>
        <TableHeader><TableRow>
          {(vi ? ["Lúc", "Kết quả", "Công cụ", "Lý do dừng", "Thời gian", "Chi phí", "Câu bị thay", "Đánh giá"] : ["Time", "Result", "Tools", "Stop reason", "Duration", "Cost", "Corrected", "Rating"])
            .map((heading) => <TableHead key={heading} scope="col">{heading}</TableHead>)}
        </TableRow></TableHeader>
        <TableBody>{report.turns.map((turn) => <TableRow key={turn.id}>
          <TableCell>{new Date(turn.at).toLocaleString(vi ? "vi-VN" : "en-US", { timeZone: "Asia/Ho_Chi_Minh", dateStyle: "medium", timeStyle: "short" })}</TableCell>
          <TableCell>{modes[turn.mode] ?? turn.mode}{turn.reason && ` (${logWord(turn.reason, locale)})`}</TableCell>
          <TableCell>{turn.tools.map((tool) => logWord(tool, locale)).join(", ") || "—"}</TableCell>
          <TableCell>{turn.stops.map((stop) => logWord(stop, locale)).join(", ") || "—"}</TableCell>
          <TableCell>{decimal(turn.milliseconds / 1000, 1)} s</TableCell>
          <TableCell>{usd(turn.nanodollars)}</TableCell>
          <TableCell>{turn.corrections.map((kind) => corrections[kind] ?? kind).join(", ") || "—"}</TableCell>
          <TableCell>{turn.helpful === null ? "—" : turn.helpful ? (vi ? "Hữu ích" : "Helpful") : (vi ? "Chưa hữu ích" : "Not helpful")}</TableCell>
        </TableRow>)}</TableBody>
      </Table>
    </>}
  </section>;
}

export function Admin({ locale, setLocale, dark, setDark, shopHeader }: { locale: Locale; setLocale: (locale: Locale) => void; dark: boolean; setDark: (dark: boolean) => void; shopHeader: ReactNode }) {
  const vi = locale === "vi";
  const [profile, setProfile] = useState<Profile | null>();
  const [twoStep, setTwoStep] = useState(false);
  const [sessionRetry, setSessionRetry] = useState(0);
  const [sessionError, setSessionError] = useState(false);
  const [loginFailure, setLoginFailure] = useState<"credentials" | "connection">();
  const [signOutError, setSignOutError] = useState(false);
  const [busy, setBusy] = useState(false);
  const [counts, setCounts] = useState<Record<string, number | undefined>>({});
  const count = useCallback((path: string, value?: number) => setCounts((old) => ({ ...old, [path]: value })), []);

  useEffect(() => {
    const controller = new AbortController();
    void request<Profile>("/me", { signal: controller.signal }).then((user) => {
      if (!controller.signal.aborted) setProfile(user);
    }, (failure) => {
      if (controller.signal.aborted) return;
      if (failure instanceof RequestError && failure.status === 401) setProfile(null);
      else setSessionError(true);
    });
    return () => controller.abort();
  }, [sessionRetry]);

  const { forget } = useChat();

  async function signIn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setLoginFailure(undefined);
    try {
      await pendingTwoStepSignOut();
      const result = await request<SignInResult>("/auth/login", {
        method: "POST", body: JSON.stringify({ email: form.get("email"), password: form.get("password") }),
      });
      if ("two_step_required" in result) {
        setTwoStep(true);
        return;
      }
      setProfile(result);
      forget(false);
    } catch (failure) {
      setLoginFailure(failure instanceof RequestError && failure.status === 401 ? "credentials" : "connection");
    } finally {
      setBusy(false);
    }
  }

  async function signOut() {
    setBusy(true);
    setSignOutError(false);
    try {
      await request("/logout", { method: "POST" });
      clearDraft();
      clearRecentlyViewed();
      forget(false);
      setProfile(null);
    } catch {
      setSignOutError(true);
    } finally {
      setBusy(false);
    }
  }

  const allowed = profile?.role === "admin" || profile?.role === "staff";
  if (profile === undefined || sessionError || profile && !allowed) return <>
    <a className="skip-link" href="#main">{vi ? "Tới nội dung" : "Skip to content"}</a>
    {shopHeader}
    <main id="main" tabIndex={-1} className="admin-access">
      {sessionError ? <ErrorState title={vi ? "Không kiểm tra được tài khoản." : "Could not check the account."} action={
        <Button type="button" variant="outline" onClick={() => { setSessionError(false); setSessionRetry((value) => value + 1); }}>{vi ? "Thử lại" : "Try again"}</Button>
      } /> : profile ? <section className="admin-access-panel">
        <p className="admin-access-email">{profile.email}</p>
        <PageHeader title={vi ? "Khu vực dành cho nhân viên" : "Staff only"} />
        <Button render={<Link to="/account" />}>{vi ? "Về tài khoản" : "Back to account"}</Button>
        <Link to="/">{vi ? "Về cửa hàng" : "Back to shop"}</Link>
      </section> : <Loading locale={locale} />}
    </main>
  </>;
  const accountLabel = vi ? "Tài khoản" : "Account";
  const accountSettings = <>
      {profile && <p className="desk-account-email">{profile.email}</p>}
      <label className="desk-account-language">{vi ? "Ngôn ngữ" : "Language"}
        <NativeSelect value={locale} onChange={(event) => setLocale(event.target.value === "en" ? "en" : "vi")}>
          <NativeSelectOption value="vi" lang="vi">Tiếng Việt</NativeSelectOption>
          <NativeSelectOption value="en" lang="en">English</NativeSelectOption>
        </NativeSelect>
      </label>
      <Button variant="outline" aria-pressed={dark} onClick={() => setDark(!dark)}>{vi ? "Giao diện tối" : "Dark theme"}</Button>
      <p className="desk-data-note desk-account-sound">{vi ? "Âm thanh · Tắt ở trang quản trị" : "Sound · Off in admin"}</p>
      <div className="desk-account-bird"><BirdControls locale={locale} /></div>
      {profile && <>
        <DeskApp locale={locale} />
        <Button variant="outline" disabled={busy} onClick={() => void signOut()}>{vi ? "Đăng xuất" : "Sign out"}</Button>
      </>}
  </>;
  const account = <Popover>
    <PopoverTrigger className="desk-account-trigger" aria-label={accountLabel}><CircleUserRound aria-hidden="true" /></PopoverTrigger>
    <PopoverContent align="end" keepMounted className="desk-account-menu"><PopoverTitle>{accountLabel}</PopoverTitle>{accountSettings}</PopoverContent>
  </Popover>;
  const loginAlert = useCallback((element: HTMLParagraphElement | null) => element?.focus(), []);
  const denied = <section className="admin-panel desk-denied">
    <PageHeader title={vi ? "Bạn không có quyền truy cập" : "Access denied"} description={vi ? "Trang này dành cho quản trị viên." : "This page is for administrators."} />
    <Button render={<Link to="/admin/orders" />}>{vi ? "Về đơn hàng" : "Back to orders"}</Button>
  </section>;
  const signedOut = <main id="main" tabIndex={-1} className="admin-main desk-access-main">
    {twoStep ? <section className="admin-panel desk-sign-in">
          <TwoStepPrompt locale={locale} onBack={() => setTwoStep(false)} onVerified={(user) => {
            setTwoStep(false);
            setProfile(user);
            forget(false);
          }} />
        </section>
      : <form className="admin-panel desk-sign-in" method="post" onSubmit={(event) => void signIn(event)}>
          <PageHeader title={vi ? "Đăng nhập nhân viên" : "Staff sign-in"} />
          {loginFailure && <p ref={loginAlert} tabIndex={-1} role="alert">{loginFailure === "credentials"
            ? (vi ? "Không đăng nhập được. Kiểm tra email và mật khẩu." : "Sign-in failed. Check your email and password.")
            : (vi ? "Không kết nối được. Thử lại." : "Could not connect. Try again.")}</p>}
          <label>Email<input name="email" type="email" autoComplete="username" required
            onInvalid={(event) => { if (event.currentTarget.validity.valueMissing) event.currentTarget.setCustomValidity(vi ? "Nhập email" : "Enter your email"); }}
            onInput={(event) => event.currentTarget.setCustomValidity("")} /></label>
          <label>{vi ? "Mật khẩu" : "Password"}<input name="password" type="password" autoComplete="current-password" required
            onInvalid={(event) => { if (event.currentTarget.validity.valueMissing) event.currentTarget.setCustomValidity(vi ? "Nhập mật khẩu" : "Enter your password"); }}
            onInput={(event) => event.currentTarget.setCustomValidity("")} /></label>
          <WaitButton type="submit" busy={busy}>{busy ? (vi ? "Đang đăng nhập…" : "Signing in…") : loginFailure ? (vi ? "Đăng nhập lại" : "Try signing in again") : (vi ? "Đăng nhập" : "Sign in")}</WaitButton>
        </form>}
    <div className="desk-access-settings">{accountSettings}</div>
    {signOutError && <p role="alert">{vi ? "Không thể hoàn tất yêu cầu." : "Could not complete the request."}</p>}
  </main>;
  return <NavCount value={count}><div className="admin-shell" data-admin-theme={dark ? "dark" : "light"}>
    <a className="skip-link" href="#main">{vi ? "Tới nội dung" : "Skip to content"}</a>
    {!allowed ? <div className="desk-access">
      <header className="desk-access-header"><BrandLink to="/admin" /><Link to="/">{vi ? "Cửa hàng" : "View shop"} ↗</Link></header>
      {signedOut}
    </div> : <SidebarProvider className="desk-layout">
      <AdminNav locale={locale} role={profile.role} counts={counts} account={account} accountSettings={accountSettings} />
      <div className="desk-body">
      <main id="main" tabIndex={-1} className="admin-main">
        <Routes>
          <Route path="/admin" element={profile.role === "staff" ? <Navigate replace to="/admin/orders" /> : <PageBoundary locale={locale} path="/admin"><AdminOverview locale={locale} admin /></PageBoundary>} />
          <Route path="/admin/orders" element={<StaffOrders locale={locale} />} />
          <Route path="/admin/counter" element={<PageBoundary locale={locale} path="/admin/counter"><CounterSales locale={locale} email={profile.email} admin={profile.role === "admin"} /></PageBoundary>} />
          <Route path="/admin/orders/:orderId/receipt" element={<PageBoundary locale={locale} path="/admin/orders/receipt"><CounterReceipt locale={locale} /></PageBoundary>} />
          <Route path="/admin/pickup-queue" element={<StaffPickupQueue locale={locale} />} />
          <Route path="/admin/orders/:orderId" element={<StaffOrder locale={locale} role={profile.role} />} />
          <Route path="/admin/stock" element={<StaffStock locale={locale} />} />
          <Route path="/admin/pickup-calendar" element={<StaffCalendar key="pickup" locale={locale} role={profile.role} mode="pickup" />} />
          <Route path="/admin/delivery-areas" element={<DeliveryAreas locale={locale} role={profile.role} />} />
          <Route path="/admin/delivery-fees" element={<DeliveryFees locale={locale} role={profile.role} />} />
          <Route path="/admin/workshop-calendar" element={<StaffCalendar key="workshop" locale={locale} role={profile.role} mode="workshop" />} />
          <Route path="/admin/users" element={profile.role === "admin" ? <StaffUsers locale={locale} email={profile.email} /> : denied} />
          <Route path="/admin/account-deletions" element={profile.role === "admin" ? <StaffDeletions locale={locale} /> : denied} />
          <Route path="/admin/returns" element={<StaffReturns locale={locale} />} />
          <Route path="/admin/refunds" element={profile.role === "admin" ? <PageBoundary locale={locale} path="/admin/refunds"><StaffRefunds locale={locale} /></PageBoundary> : denied} />
          <Route path="/admin/mail-failures" element={profile.role === "admin" ? <PageBoundary locale={locale} path="/admin/mail-failures"><StaffMailFailures locale={locale} /></PageBoundary> : denied} />
          <Route path="/admin/reviews" element={profile.role === "admin" ? <AllReviews locale={locale} /> : denied} />
          <Route path="/admin/revenue" element={profile.role === "admin" ? <PageBoundary locale={locale} path="/admin/revenue"><StaffRevenue locale={locale} /></PageBoundary> : denied} />
          <Route path="/admin/reconciliation" element={profile.role === "admin" ? <PageBoundary locale={locale} path="/admin/reconciliation"><StaffReconciliation locale={locale} /></PageBoundary> : denied} />
          <Route path="/admin/workshop-report" element={profile.role === "admin" ? <PageBoundary locale={locale} path="/admin/workshop-report"><StaffWorkshopReport locale={locale} /></PageBoundary> : denied} />
          <Route path="/admin/forecast" element={profile.role === "admin" ? <PageBoundary locale={locale} path="/admin/forecast"><StaffForecast locale={locale} kinds={kinds} /></PageBoundary> : denied} />
          <Route path="/admin/assistant" element={profile.role === "admin" ? <AssistantSettings locale={locale} /> : denied} />
          <Route path="/admin/knowledge" element={profile.role === "admin" ? <PageBoundary locale={locale} path="/admin/knowledge"><StaffKnowledge locale={locale} /></PageBoundary> : denied} />
          <Route path="/admin/discounts" element={profile.role === "admin" ? <AdminDiscounts locale={locale} /> : denied} />
          <Route path="/admin/services" element={profile.role === "admin" ? <AdminServices locale={locale} /> : denied} />
          <Route path="/admin/price-suggestions" element={profile.role === "admin" ? <PageBoundary locale={locale} path="/admin/price-suggestions"><AdminPrices locale={locale} /></PageBoundary> : denied} />
          <Route path="/admin/audit" element={profile.role === "admin" ? <StaffAudit locale={locale} /> : denied} />
          <Route path="/admin/products" element={<ProductList locale={locale} role={profile.role} />} />
          <Route path="/admin/products/new" element={profile.role === "admin" ? <PageBoundary locale={locale} path="/admin/products/new"><AdminProductNew locale={locale} /></PageBoundary> : denied} />
          <Route path="/admin/products/:slug" element={<ProductEditor locale={locale} role={profile.role} />} />
          <Route path="/admin/products/:slug/photos" element={profile.role === "admin" ? <StaffProductPhotos locale={locale} /> : denied} />
          <Route path="/admin/categories" element={profile.role === "admin" ? <StaffCategories locale={locale} /> : denied} />
          <Route path="/admin/brands" element={profile.role === "admin" ? <PageBoundary locale={locale} path="/admin/brands"><AdminBrandsTags locale={locale} /></PageBoundary> : denied} />
          <Route path="/admin/size-rules" element={profile.role === "admin" ? <PageBoundary locale={locale} path="/admin/size-rules"><AdminSizeRules locale={locale} /></PageBoundary> : denied} />
          <Route path="/admin/hotspots" element={profile.role === "admin" ? <PageBoundary locale={locale} path="/admin/hotspots"><AdminHotspots locale={locale} /></PageBoundary> : denied} />
          <Route path="/admin/fit-evidence" element={profile.role === "admin" ? <PageBoundary locale={locale} path="/admin/fit-evidence"><AdminFitEvidence locale={locale} /></PageBoundary> : denied} />
          {profile.role === "admin" && <Route path="/admin/journal" element={<AdminJournalList locale={locale} />} />}
          {profile.role === "admin" && <Route path="/admin/journal/edit/:slug?" element={<AdminJournalEditor locale={locale} />} />}
          {profile.role === "admin" && <Route path="/admin/journal/preview/:slug" element={<AdminJournalPreview locale={locale} />} />}
          <Route path="/admin/community" element={<PageBoundary locale={locale} path="/admin/community"><AdminCommunity locale={locale} /></PageBoundary>} />
          <Route path="/admin/builds" element={<PageBoundary locale={locale} path="/admin/builds"><AdminBuilds locale={locale} /></PageBoundary>} />
          <Route path="/admin/rides" element={<PageBoundary locale={locale} path="/admin/rides"><AdminRides locale={locale} /></PageBoundary>} />
          <Route path="/admin/launch" element={profile.role === "admin" ? <PageBoundary locale={locale} path="/admin/launch"><AdminLaunch locale={locale} /></PageBoundary> : denied} />
          <Route path="/admin/rewards" element={profile.role === "admin" ? <><AdminRewards locale={locale} /><PageBoundary locale={locale} path="/admin/rewards"><AdminPointOffers locale={locale} /></PageBoundary></> : denied} />
          <Route path="/admin/csv" element={<AdminCsv locale={locale} canImport={profile.role === "admin"} />} />
          <Route path="/admin/workshop/assessments" element={<PageBoundary locale={locale} path="/admin/workshop/assessments"><AssessmentDesk locale={locale} admin={profile.role === "admin"} refused={workRefused} /></PageBoundary>} />
          <Route path="/admin/trade-ins" element={<TradeInDesk locale={locale} admin={profile.role === "admin"} />} />
          <Route path="/admin/support" element={<Support locale={locale} />} />
          <Route path="*" element={<h1>{vi ? "Không tìm thấy trang" : "Page not found"}</h1>} />
        </Routes>
      {signOutError && <p role="alert">{vi ? "Không thể hoàn tất yêu cầu." : "Could not complete the request."}</p>}
    </main>
      </div>
    </SidebarProvider>}
    <Toaster />
  </div></NavCount>;
}
