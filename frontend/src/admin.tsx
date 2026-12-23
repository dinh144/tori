import { Support } from "./support";
import { StaffAudit } from "./staff-audit";
import { AdminJournalEditor } from "./admin-journal-editor";
import { AdminJournalList } from "./admin-journal-list";
import { AdminJournalPreview } from "./admin-journal-preview";
import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { Link, Navigate, Route, Routes, useParams } from "react-router";
import { PointerControl } from "./bird-controls";
import { BirdMark, BrandLink } from "./bird-mark";
import { SiteFooter } from "./site-footer";
import { DeliveryAreas } from "./delivery-areas";
import { DeliveryFees } from "./delivery-fees";
import type { Locale } from "./api";
import { AdminCsv } from "./admin-csv";
import { stepNames } from "./assistant-trace";
import { AdminRewards } from "./admin-rewards";
import { clearDraft } from "./checkout-draft";
import { StaffOrder, StaffOrders } from "./staff-orders";
import { ReviewDesk } from "./review-desk";
import { StaffCategories, type Category } from "./staff-categories";
import { StaffProductPhotos } from "./staff-product-photos";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { NativeSelect, NativeSelectOption } from "./components/ui/native-select";
import { StaffPickupQueue } from "./staff-pickup-queue";
import { StaffCalendar, StaffRevenue, StaffStock, StaffUsers } from "./staff-operations";
import { AdminDiscounts } from "./admin-discounts";
import { request, RequestError, useAdminData } from "./staff-request";
import { AssessmentDesk } from "./workshop";
import { Table, TableBody, TableCaption, TableCell, TableHead, TableHeader, TableRow } from "./components/ui/table";
import "./staff-desk.css";

type Profile = { email: string; role: string };
type Card = { slug: string; name: string; kind: string; category: string; published: boolean };
type Translation = { name: string; description: string };
type Product = Omit<Card, "name"> & {
  revision: number;
  lifecycle: string;
  provenance: { id?: string; price?: { vnd: number; source: { accessed_on: string } } | null; official_logo?: object | null };
  translations: Partial<Record<Locale, Translation>>;
  stock: { sku: string; store: string; available: number }[];
};

const kinds = {
  bike: ["Xe đạp", "Bikes"], accessory: ["Phụ kiện", "Accessories"],
  helmet: ["Mũ bảo hiểm", "Helmets"], part: ["Phụ tùng", "Parts"],
  tool: ["Dụng cụ", "Tools"], wear: ["Trang phục", "Clothing"],
  electronics: ["Thiết bị điện tử", "Electronics"],
};

function ProductList({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const [kind, setKind] = useState("");
  const [category, setCategory] = useState("");
  const [search, setSearch] = useState("");
  const [offset, setOffset] = useState(0);
  const categoryList = useAdminData<Category[]>("/admin/categories");
  const query = new URLSearchParams({ locale, limit: "31", offset: String(offset), ...(kind ? { kind } : {}), ...(category ? { category } : {}), ...(search ? { search } : {}) });
  const { data, error } = useAdminData<Card[]>(`/admin/products?${query}`);
  return <>
    <h1>{vi ? "Sản phẩm" : "Products"}</h1>
    <div className="admin-panel grid gap-2 sm:grid-cols-3">
    <label>{vi ? "Nhóm sản phẩm" : "Product group"} <NativeSelect value={kind} onChange={(event) => { setKind(event.target.value); setOffset(0); }}>
      <option value="">{vi ? "Tất cả" : "All"}</option>
      {Object.entries(kinds).map(([value, labels]) => <option key={value} value={value}>{labels[vi ? 0 : 1]}</option>)}
    </NativeSelect></label>
    <label>{vi ? "Danh mục" : "Category"}<NativeSelect value={category} onChange={(event) => { setCategory(event.target.value); setOffset(0); }}>
      <option value="">{vi ? "Tất cả" : "All"}</option>
      {categoryList.data?.map((row) => <option key={row.code} value={row.code}>{row[vi ? "name_vi" : "name_en"]}</option>)}
    </NativeSelect></label>
    <label>{vi ? "Tìm theo tên hoặc mã" : "Search name or code"}<Input value={search} maxLength={180} onChange={(event) => { setSearch(event.target.value); setOffset(0); }} /></label>
    </div>
    {error ? <p role="status">{vi ? "Không tải được sản phẩm." : "Could not load products."}</p>
      : data ? data.length ? <ul className="admin-product-list">{data.slice(0, 30).map((product) => <li key={product.slug}>
        <Link to={`/admin/products/${encodeURIComponent(product.slug)}`}>
          <strong>{product.name}</strong>
          <span>{product.published ? (vi ? "Đã đăng" : "Published") : (vi ? "Bản nháp" : "Draft")}</span>
          <span aria-hidden="true">↗</span>
        </Link>
      </li>)}</ul> : <p>{vi ? "Không tìm thấy sản phẩm." : "No products found."}</p>
      : <p role="status">{vi ? "Đang tải…" : "Loading…"}</p>}
    <div className="flex flex-wrap gap-2">
      <Button type="button" variant="outline" disabled={offset === 0} onClick={() => setOffset(offset - 30)}>{vi ? "Trang trước" : "Previous"}</Button>
      <Button type="button" variant="outline" disabled={!data || data.length <= 30} onClick={() => setOffset(offset + 30)}>{vi ? "Trang sau" : "Next"}</Button>
    </div>
  </>;
}

const emptyTranslation = { name: "", description: "" };

function ProductEditor({ locale, role }: { locale: Locale; role: string }) {
  const { slug = "" } = useParams();
  const vi = locale === "vi";
  const path = `/admin/products/${encodeURIComponent(slug)}?locale=${locale}`;
  const { data, setData, error } = useAdminData<Product>(path);
  const categoryList = useAdminData<Category[]>("/admin/categories");
  const [saveStatus, setSaveStatus] = useState<"idle" | "saving" | "saved" | "conflict" | "error">("idle");
  const readonly = role !== "admin";
  const messages = {
    idle: "",
    saving: vi ? "Đang lưu…" : "Saving…",
    saved: vi ? "Đã lưu." : "Saved.",
    conflict: vi ? "Sản phẩm đã thay đổi. Tải lại trang trước khi lưu." : "The product changed. Reload before saving.",
    error: vi ? "Không lưu được thay đổi." : "Could not save changes.",
  };

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!data) return;
    setSaveStatus("saving");
    const form = new FormData(event.currentTarget);
    function translation(language: Locale) {
      return { name: form.get(`${language}-name`), description: form.get(`${language}-description`) };
    }
    try {
      const updated = await request<Product>(path, {
        method: "PATCH",
        body: JSON.stringify({ revision: data.revision, vi: translation("vi"), en: translation("en"),
          category: form.get("category"), lifecycle: form.get("lifecycle") }),
      });
      setData(updated);
      setSaveStatus("saved");
    } catch (e) {
      setSaveStatus(e instanceof RequestError && e.status === 409 ? "conflict" : "error");
    }
  }

  return <>
    <Link className="back-link" to="/admin/products">← {vi ? "Sản phẩm" : "Products"}</Link>
    {error ? <p role="status">{vi ? "Không tải được sản phẩm." : "Could not load product."}</p>
      : data ? <>
        <h1>{data.translations[locale]?.name ?? data.slug}</h1>
        {!readonly && <Link className="back-link" to={`/admin/products/${encodeURIComponent(slug)}/photos`}>{vi ? "Ảnh sản phẩm" : "Product photos"} ↗</Link>}
        <div className="admin-editor">
          <form className="admin-panel" key={`${slug}:${data.revision}`} onSubmit={(event) => void save(event)}>
            <h2>{vi ? "Nội dung" : "Product details"}</h2>
            <label>{vi ? "Danh mục" : "Category"}<NativeSelect name="category" defaultValue={data.category} disabled={readonly || saveStatus === "saving"}>
              <option value={data.category}>{categoryList.data?.find((row) => row.code === data.category)?.[vi ? "name_vi" : "name_en"] ?? data.category}</option>
              {categoryList.data?.filter((row) => !row.retired && row.code !== data.category).map((row) => <option key={row.code} value={row.code}>{row[vi ? "name_vi" : "name_en"]}</option>)}
            </NativeSelect></label>
            <label>{vi ? "Trạng thái" : "Status"}<select name="lifecycle" defaultValue={data.lifecycle} disabled={readonly || saveStatus === "saving"}>
              <option value="draft">{vi ? "Bản nháp" : "Draft"}</option>
              <option value="active">{vi ? "Đã đăng" : "Published"}</option>
              <option value="archived">{vi ? "Đã lưu trữ" : "Archived"}</option>
            </select></label>
            {data.provenance.id && <p>
              {data.provenance.price
                ? `${new Intl.NumberFormat(locale, { style: "currency", currency: "VND" }).format(data.provenance.price.vnd)} · ${data.provenance.price.source.accessed_on}`
                : vi ? "Giá chưa xác minh" : "Price unverified"}
              {data.provenance.official_logo === null && (vi ? " · Logo chưa xác minh" : " · Logo unverified")}
            </p>}
            {(["vi", "en"] as const).map((language) => {
              const value = data.translations[language] ?? emptyTranslation;
              return <fieldset key={language} disabled={saveStatus === "saving"}>
                <legend>{language === "vi" ? "Tiếng Việt" : "English"}</legend>
                <label>{vi ? "Tên" : "Name"}<input name={`${language}-name`} defaultValue={value.name} required maxLength={180} readOnly={readonly} /></label>
                <label>{vi ? "Mô tả" : "Description"}<textarea name={`${language}-description`} defaultValue={value.description} maxLength={5000} readOnly={readonly} /></label>
              </fieldset>;
            })}
            {!readonly && <button className="inverse" disabled={saveStatus === "saving" || saveStatus === "conflict"}>{vi ? "Lưu thay đổi" : "Save changes"}</button>}
            {saveStatus !== "idle" && <p className="admin-status" role="status">{messages[saveStatus]}</p>}
          </form>
          <section className="admin-panel admin-stock">
            <h2>{vi ? "Tồn kho" : "Stock"}</h2>
            {data.stock.length ? <ul>{data.stock.map(({ sku, store, available }) =>
              <li key={`${sku}:${store}`}><div><strong>{store}</strong><small>{sku}</small></div><span>{available}</span></li>
            )}</ul> : <p>{vi ? "Chưa có tồn kho." : "No inventory recorded."}</p>}
          </section>
        </div>
        {!readonly && <ReviewDesk key={slug} slug={slug} locale={locale} />}
      </> : <p role="status">{vi ? "Đang tải…" : "Loading…"}</p>}
  </>;
}

type AssistantSetting = { enabled: boolean; daily_nanodollars: number | null; monthly_nanodollars: number | null };
type AssistantReport = {
  today_nanodollars: number; month_nanodollars: number; helpful: number; unhelpful: number; corrected: number;
  turns: { id: string; at: string; mode: string; reason: string | null; tools: string[]; stops: string[]; milliseconds: number; nanodollars: number; helpful: boolean | null; corrections: string[] }[];
};

function AssistantSettings({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const { data, error, setData } = useAdminData<AssistantSetting>("/admin/assistant");
  const steps = { ...stepNames[locale], get_my_orders: vi ? "Xem đơn của khách" : "Read the visitor's orders" } as Record<string, string>;
  const headings = vi ? ["Lúc", "Kết quả", "Các bước đã tra", "Lý do dừng", "Thời gian", "Chi phí", "Câu bị thay", "Đánh giá"] : ["Time", "Result", "Look-up steps", "Stop reason", "Duration", "Cost", "Corrected", "Rating"];
  const [only, setOnly] = useState("");
  const { data: report, error: reportError } = useAdminData<AssistantReport>(`/admin/assistant/turns${only && `?only=${only}`}`);
  const [saving, setSaving] = useState(false);
  const [failed, setFailed] = useState(false);
  const usd = (nanodollars: number, digits = 2) => `US$${(nanodollars / 1e9).toFixed(digits)}`;
  const corrections: Record<string, string> = vi
    ? { price: "giá", stock: "tồn kho", size: "cỡ", offer: "ưu đãi", warranty: "bảo hành", service: "dịch vụ", product: "sản phẩm lạ", length: "quá dài" }
    : { price: "price", stock: "stock", size: "size", offer: "offer", warranty: "warranty", service: "service", product: "unknown product", length: "too long" };
  const modes: Record<string, string> = vi
    ? { model: "AI trả lời", handover: "Chuyển nhân viên", fallback: "Dự phòng", stopped: "Khách dừng" }
    : { model: "AI answer", handover: "Sent to staff", fallback: "Fallback", stopped: "Visitor stopped" };

  const reasons: Record<string, string> = vi
    ? { timeout: "quá thời gian", unavailable: "AI lỗi hoặc câu trả lời hỏng", disabled: "AI đang tắt", budget: "hết mức chi", turn_limit: "khách hết lượt trong ngày", no_model: "chưa cài AI", bot_paused: "nhân viên đang trả lời", session_required: "khách hết phiên đăng nhập" }
    : { timeout: "timed out", unavailable: "AI error or unusable answer", disabled: "AI is off", budget: "spending cap reached", turn_limit: "visitor used all turns today", no_model: "AI not set up", bot_paused: "staff are answering", session_required: "visitor's sign-in ended" };

  async function save(change: Partial<AssistantSetting>) {
    if (saving) return;
    setSaving(true);
    setFailed(false);
    try {
      setData(await request("/admin/assistant", { method: "PATCH", body: JSON.stringify(change) }));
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
        <small>{vi ? "Để trống là không giới hạn." : "Leave empty for no cap."}</small>
        <Button type="submit" disabled={saving}>{vi ? "Lưu mức chi" : "Save caps"}</Button>
      </form>
    </>}
    {!data && !error && <p role="status">{vi ? "Đang tải…" : "Loading…"}</p>}
    {(error || failed) && <p role="alert">{vi ? "Không thể lưu hoặc tải cài đặt." : "Could not load or save the setting."}</p>}
    {reportError && <p role="alert">{vi ? "Không thể tải nhật ký AI." : "Could not load the AI log."}</p>}
    <label>{vi ? "Lọc lượt" : "Filter turns"}
      <NativeSelect value={only} onChange={(event) => setOnly(event.target.value)}>
        {(vi ? [["", "Tất cả"], ["fallback", "Dự phòng"], ["corrected", "Có câu bị thay"], ["unhelpful", "Khách chấm chưa hữu ích"]]
          : [["", "All"], ["fallback", "Fallback"], ["corrected", "Corrected"], ["unhelpful", "Rated not helpful"]])
          .map(([value, name]) => <NativeSelectOption key={value} value={value}>{name}</NativeSelectOption>)}
      </NativeSelect></label>
    {report && <>
      <p>{vi ? "Hôm nay" : "Today"} {usd(report.today_nanodollars, 4)} · {vi ? "Tháng này" : "This month"} {usd(report.month_nanodollars, 4)} · {vi ? "Hữu ích" : "Helpful"} {report.helpful} · {vi ? "Chưa hữu ích" : "Not helpful"} {report.unhelpful} · {vi ? "Có câu bị thay" : "Corrected answers"} {report.corrected}</p>
      <Table role="table" className="assistant-turns">
        <TableCaption>{vi ? "50 lượt gần nhất, không lưu nội dung chat trong bảng này" : "Latest 50 turns; this table holds no chat text"}</TableCaption>
        <TableHeader role="rowgroup"><TableRow role="row">
          {headings.map((heading) => <TableHead key={heading} role="columnheader" scope="col">{heading}</TableHead>)}
        </TableRow></TableHeader>
        <TableBody role="rowgroup">{report.turns.map((turn) => <TableRow role="row" key={turn.id}>
          <TableCell role="cell" data-label={headings[0]}>{new Date(turn.at).toLocaleString(locale, { timeZone: "Asia/Ho_Chi_Minh", dateStyle: "short", timeStyle: "short" })}</TableCell>
          <TableCell role="cell" data-label={headings[1]} className="min-w-32 whitespace-normal">{modes[turn.mode] ?? turn.mode}{turn.reason && ` (${reasons[turn.reason] ?? turn.reason})`}</TableCell>
          <TableCell role="cell" data-label={headings[2]} className="min-w-52 whitespace-normal">{turn.tools.length
            ? <ol className="m-0 pl-5">{turn.tools.map((tool, index) => <li key={index}>{steps[tool] ?? tool}</li>)}</ol> : "—"}</TableCell>
          <TableCell role="cell" data-label={headings[3]} className="whitespace-normal">{turn.stops.join(", ") || "—"}</TableCell>
          <TableCell role="cell" data-label={headings[4]}>{(turn.milliseconds / 1000).toFixed(1)} s</TableCell>
          <TableCell role="cell" data-label={headings[5]}>{usd(turn.nanodollars, 4)}</TableCell>
          <TableCell role="cell" data-label={headings[6]}>{turn.corrections.map((kind) => corrections[kind] ?? kind).join(", ") || "—"}</TableCell>
          <TableCell role="cell" data-label={headings[7]}>{turn.helpful === null ? "—" : turn.helpful ? (vi ? "Hữu ích" : "Helpful") : (vi ? "Chưa hữu ích" : "Not helpful")}</TableCell>
        </TableRow>)}</TableBody>
      </Table>
      {!report.turns.length && <p>{vi ? "Không có lượt nào." : "No turns."}</p>}
    </>}
  </section>;
}

export function Admin({ locale, dark, setDark }: { locale: Locale; dark: boolean; setDark: (dark: boolean) => void }) {
  const vi = locale === "vi";
  const [profile, setProfile] = useState<Profile | null>();
  const [error, setError] = useState(false);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    void request<Profile>("/me", { signal: controller.signal }).then(setProfile, (failure) => {
      if (!controller.signal.aborted) {
        setProfile(null);
        if (!(failure instanceof RequestError) || failure.status !== 401) setError(true);
      }
    });
    return () => controller.abort();
  }, []);

  async function signIn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError(false);
    try {
      setProfile(await request<Profile>("/auth/login", {
        method: "POST", body: JSON.stringify({ email: form.get("email"), password: form.get("password") }),
      }));
    } catch {
      setError(true);
    } finally {
      setBusy(false);
    }
  }

  async function signOut() {
    setBusy(true);
    setError(false);
    try {
      await request("/logout", { method: "POST" });
      clearDraft();
      setProfile(null);
    } catch {
      setError(true);
    } finally {
      setBusy(false);
    }
  }

  const allowed = profile?.role === "admin" || profile?.role === "staff";
  return <div className="admin-shell" data-admin-theme={dark ? "dark" : "light"}>
    <aside className="admin-sidebar">
      <BrandLink to="/admin" />
      <nav aria-label={vi ? "Quản trị" : "Administration"}>
        {allowed && <Link to="/admin/orders">{vi ? "Đơn hàng" : "Orders"}</Link>}
        {allowed && <Link to="/admin/pickup-queue">{vi ? "Hàng chờ nhận tại cửa hàng" : "Pickup queue"}</Link>}
        {allowed && <Link to="/admin/stock">{vi ? "Kho hàng" : "Inventory"}</Link>}
        {allowed && <Link to="/admin/pickup-calendar">{vi ? "Lịch nhận hàng" : "Pickup calendar"}</Link>}
        {allowed && <Link to="/admin/delivery-areas">{vi ? "Khu vực giao hàng" : "Delivery areas"}</Link>}
        {allowed && <Link to="/admin/delivery-fees">{vi ? "Phí giao hàng" : "Shipping fees"}</Link>}
        {allowed && <Link to="/admin/workshop-calendar">{vi ? "Lịch xưởng" : "Workshop calendar"}</Link>}
        {profile?.role === "admin" && <Link to="/admin/users">{vi ? "Người dùng" : "Users"}</Link>}
        {profile?.role === "admin" && <Link to="/admin/revenue">{vi ? "Doanh thu" : "Revenue"}</Link>}
        {profile?.role === "admin" && <Link to="/admin/assistant">{vi ? "Trợ lý AI" : "AI assistant"}</Link>}
        {profile?.role === "admin" && <Link to="/admin/discounts">{vi ? "Mã giảm giá" : "Discounts"}</Link>}
        {profile?.role === "admin" && <Link to="/admin/audit">{vi ? "Nhật ký thay đổi" : "Change log"}</Link>}
        {allowed && <Link to="/admin/products">{vi ? "Sản phẩm" : "Products"}</Link>}
        {profile?.role === "admin" && <Link to="/admin/categories">{vi ? "Danh mục sản phẩm" : "Product categories"}</Link>}
        {profile?.role === "admin" && <Link to="/admin/journal">{vi ? "Nhật ký" : "Journal"}</Link>}
        {profile?.role === "admin" && <Link to="/admin/rewards">{vi ? "Điểm thưởng" : "Rewards"}</Link>}
        {allowed && <Link to="/admin/csv">{vi ? "Dữ liệu CSV" : "CSV data"}</Link>}
        {allowed && <Link to="/admin/workshop/assessments">{vi ? "Lịch kiểm tra xe" : "Repair assessments"}</Link>}
        {allowed && <Link to="/admin/support">{vi ? "Hỗ trợ" : "Support"}</Link>}
        <Link to="/">{vi ? "Cửa hàng" : "View shop"} ↗</Link>
      </nav>
      <div className="admin-appearance">
        <button aria-pressed={dark} onClick={() => setDark(!dark)}>{vi ? "Giao diện tối" : "Dark theme"}</button>
        <PointerControl locale={locale} /><Link to="/assistant" className="chat-button" aria-label={vi ? "Trò chuyện với Tori" : "Chat with Tori"}><BirdMark /></Link>
      </div>
    </aside>
    <main className="admin-main">
      {profile && <div className="admin-account">
        <span>{profile.email}</span>
        <button disabled={busy} onClick={() => void signOut()}>{vi ? "Đăng xuất" : "Sign out"}</button>
      </div>}
      {profile === undefined ? <p role="status">{vi ? "Đang tải…" : "Loading…"}</p>
        : profile === null ? <form className="admin-panel admin-login" onSubmit={(event) => void signIn(event)}>
          <h1>{vi ? "Đăng nhập quản trị" : "Workspace sign-in"}</h1>
          <label>Email<input name="email" type="email" autoComplete="username" required /></label>
          <label>{vi ? "Mật khẩu" : "Password"}<input name="password" type="password" autoComplete="current-password" required /></label>
          <button className="inverse" disabled={busy}>{vi ? "Đăng nhập" : "Sign in"}</button>
        </form> : !allowed ? <h1>{vi ? "Bạn không có quyền truy cập" : "Access denied"}</h1> : <Routes>
          <Route path="/admin" element={<Navigate to="/admin/orders" replace />} />
          <Route path="/admin/orders" element={<StaffOrders locale={locale} />} />
          <Route path="/admin/pickup-queue" element={<StaffPickupQueue locale={locale} />} />
          <Route path="/admin/orders/:orderId" element={<StaffOrder locale={locale} role={profile.role} />} />
          <Route path="/admin/stock" element={<StaffStock locale={locale} />} />
          <Route path="/admin/pickup-calendar" element={<StaffCalendar key="pickup" locale={locale} role={profile.role} mode="pickup" />} />
          <Route path="/admin/delivery-areas" element={<DeliveryAreas locale={locale} role={profile.role} />} />
          <Route path="/admin/delivery-fees" element={<DeliveryFees locale={locale} role={profile.role} />} />
          <Route path="/admin/workshop-calendar" element={<StaffCalendar key="workshop" locale={locale} role={profile.role} mode="workshop" />} />
          <Route path="/admin/users" element={profile.role === "admin" ? <StaffUsers locale={locale} email={profile.email} /> : <h1>{vi ? "Bạn không có quyền truy cập" : "Access denied"}</h1>} />
          <Route path="/admin/revenue" element={profile.role === "admin" ? <StaffRevenue locale={locale} /> : <h1>{vi ? "Bạn không có quyền truy cập" : "Access denied"}</h1>} />
          <Route path="/admin/assistant" element={profile.role === "admin" ? <AssistantSettings locale={locale} /> : <h1>{vi ? "Bạn không có quyền truy cập" : "Access denied"}</h1>} />
          <Route path="/admin/discounts" element={profile.role === "admin" ? <AdminDiscounts locale={locale} /> : <h1>{vi ? "Bạn không có quyền truy cập" : "Access denied"}</h1>} />
          <Route path="/admin/audit" element={profile.role === "admin" ? <StaffAudit locale={locale} /> : <h1>{vi ? "Bạn không có quyền truy cập" : "Access denied"}</h1>} />
          <Route path="/admin/products" element={<ProductList locale={locale} />} />
          <Route path="/admin/products/:slug" element={<ProductEditor locale={locale} role={profile.role} />} />
          <Route path="/admin/products/:slug/photos" element={profile.role === "admin" ? <StaffProductPhotos locale={locale} /> : <h1>{vi ? "Bạn không có quyền truy cập" : "Access denied"}</h1>} />
          <Route path="/admin/categories" element={profile.role === "admin" ? <StaffCategories locale={locale} /> : <h1>{vi ? "Bạn không có quyền truy cập" : "Access denied"}</h1>} />
          {profile.role === "admin" && <Route path="/admin/journal" element={<AdminJournalList locale={locale} />} />}
          {profile.role === "admin" && <Route path="/admin/journal/edit/:slug?" element={<AdminJournalEditor locale={locale} />} />}
          {profile.role === "admin" && <Route path="/admin/journal/preview/:slug" element={<AdminJournalPreview locale={locale} />} />}
          <Route path="/admin/rewards" element={profile.role === "admin" ? <AdminRewards locale={locale} /> : <h1>{vi ? "Bạn không có quyền truy cập" : "Access denied"}</h1>} />
          <Route path="/admin/csv" element={<AdminCsv locale={locale} canImport={profile.role === "admin"} />} />
          <Route path="/admin/workshop/assessments" element={<AssessmentDesk locale={locale} />} />
          <Route path="/admin/support" element={<Support locale={locale} />} />
          <Route path="*" element={<Navigate to="/admin/products" replace />} />
        </Routes>}
      {error && <p role="status">{vi ? "Không thể hoàn tất yêu cầu." : "Could not complete the request."}</p>}
    </main>
    <SiteFooter admin locale={locale} />
  </div>;
}
