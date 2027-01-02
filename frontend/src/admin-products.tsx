import { useId, useRef, useState, type ComponentProps, type FormEvent, type ReactNode } from "react";
import { flushSync } from "react-dom";
import { CheckIcon, CircleIcon } from "lucide-react";
import { Link, useNavigate } from "react-router";
import { formatPrice, type Locale } from "./api";
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle } from "./components/ui/alert-dialog";
import { Button } from "./components/ui/button";
import { FieldError } from "./components/ui/field";
import { Input } from "./components/ui/input";
import { NativeSelect } from "./components/ui/native-select";
import { Textarea } from "./components/ui/textarea";
import { ConfirmButton } from "./confirm-button";
import { bigPriceChange, emptySku, keepTyped, readSku, skuChanges, skuFields, slugFrom, typedSku, type Sku, type SkuField, type SkuValues, type TypedSku } from "./sku-form";
import type { Brand, Tag } from "./admin-brands-tags";
import type { Category } from "./staff-categories";
import { kinds } from "./staff-desk-controls";
import { request, RequestError, useAdminData } from "./staff-request";
import { saved } from "./staff-saved";
import { ErrorState, Loading, PageHeader, WaitButton } from "./states";
import "./admin-products.css";

type Missing = "names" | "category" | "sku" | "price" | "photo";
type Skus = { skus: Sku[]; missing: Missing[] };
type Product = { slug: string; kind: string; lifecycle: string; revision: number; stock: { available: number }[] };

/** A field with its hint and its error below it; both are read out with it. */
function TextField({ label, hint, error, ...input }: ComponentProps<typeof Input> & { label: string; hint?: ReactNode; error?: string }) {
  const id = useId();
  return <div className="mb-3 min-w-0">
    <label className="mb-1!">{label}<Input {...input} aria-invalid={!!error || undefined} aria-describedby={[hint && `${id}-hint`, error && `${id}-error`].filter(Boolean).join(" ") || undefined} /></label>
    {hint && <small id={`${id}-hint`} className="block text-(--muted)">{hint}</small>}
    {error && <FieldError id={`${id}-error`} role={undefined}>{error}</FieldError>}
  </div>;
}

/** The first wrong field gets the focus once its message is there, so the message is read out with it. */
function showWrong(form: HTMLFormElement | null, show: () => void) {
  flushSync(show);
  const field = form?.querySelector<HTMLElement>('[aria-invalid="true"]');
  field?.blur();
  field?.focus();
}

const codeOf = (failure: unknown) => failure instanceof RequestError ? failure.code : undefined;
const notSaved = (vi: boolean) => vi ? "Chưa lưu được. Chỗ bạn gõ vẫn còn, hãy thử lại." : "Could not save. What you typed is still here; try again.";

/** Names, category and brand of a new product. It is saved as a draft that customers do not see. */
export function AdminProductNew({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const navigate = useNavigate();
  const [attempt, setAttempt] = useState(0);
  const categories = useAdminData<Category[]>(`/admin/categories?v=${attempt}`);
  const brands = useAdminData<Brand[]>("/admin/brands");
  const tags = useAdminData<Tag[]>("/admin/tags");
  const [name, setName] = useState("");
  const [kind, setKind] = useState("");
  const [slug, setSlug] = useState<string>();
  const [busy, setBusy] = useState(false);
  const [wrong, setWrong] = useState<{ field?: string; text: string }>();
  const kindError = useId();
  const categoryError = useId();
  const brandError = useId();
  const eligible = categories.data?.filter((row) => !row.retired && (!row.kinds.length || row.kinds.includes(kind))) ?? [];

  async function create(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const form = event.currentTarget;
    const values = new FormData(form);
    const text = (field: string) => String(values.get(field) ?? "").trim();
    const required = [
      ["kind", vi ? "Chọn nhóm sản phẩm." : "Choose a product group."],
      ["category", vi ? "Chọn danh mục." : "Choose a category."],
      ["vi-name", vi ? "Nhập tên tiếng Việt." : "Enter the Vietnamese name."],
      ["en-name", vi ? "Nhập tên tiếng Anh." : "Enter the English name."],
      ["slug", vi ? "Nhập địa chỉ bằng chữ thường không dấu, số và dấu gạch ngang." : "Enter an address with lowercase letters, digits and hyphens."],
    ] as const;
    for (const [field, message] of required) {
      const control = form.elements.namedItem(field) as HTMLInputElement | HTMLSelectElement;
      if (!text(field) || !control.validity.valid) {
        showWrong(form, () => setWrong({ field, text: message }));
        return;
      }
    }
    const words = (language: Locale) => ({ name: text(`${language}-name`), description: text(`${language}-description`) });
    const body = { slug: text("slug"), kind: text("kind"), category: text("category"), brand_code: text("brand_code") || null, tags: values.getAll("tags"), vi: words("vi"), en: words("en") };
    setBusy(true);
    setWrong(undefined);
    try {
      await request("/admin/products", { method: "POST", body: JSON.stringify(body) });
      saved(vi ? "Đã lưu bản nháp." : "Draft saved.");
      void navigate(`/admin/products/${body.slug}`);
    } catch (failure) {
      const code = codeOf(failure);
      showWrong(form, () => {
        setBusy(false);
        setWrong(code === "slug_taken" ? { field: "slug", text: vi ? "Địa chỉ này đã có sản phẩm khác dùng. Hãy đổi địa chỉ khác." : "Another product already uses this address. Choose another one." }
          : code === "category_retired" ? { field: "category", text: vi ? "Danh mục này vừa ngừng dùng. Hãy chọn danh mục khác." : "This category was just retired. Choose another one." }
          : code === "category_kind_mismatch" ? { field: "category", text: vi ? "Danh mục này không thuộc nhóm đã chọn." : "This category does not belong to the selected group." }
          : code?.startsWith("brand_") ? { field: "brand", text: vi ? "Thương hiệu này vừa ngừng dùng. Hãy chọn thương hiệu khác." : "This brand was just retired. Choose another one." }
          : code?.startsWith("tag_") ? { text: vi ? "Một nhãn vừa ngừng dùng. Hãy bỏ chọn nhãn đó." : "One of the tags was just retired. Clear it and save again." }
          : { text: notSaved(vi) });
      });
    }
  }

  return <>
    <Link className="back-link" to="/admin/products">← {vi ? "Sản phẩm" : "Products"}</Link>
    <PageHeader title={vi ? "Thêm sản phẩm" : "Add a product"} description={vi ? "Khách chưa thấy bản nháp." : "Drafts are private."} />
    {categories.error && !categories.refreshing ? <ErrorState title={vi ? "Không tải được danh mục." : "Couldn’t load categories."}
      action={<Button variant="outline" onClick={() => setAttempt(attempt + 1)}>{vi ? "Thử lại" : "Retry"}</Button>} />
      : !categories.data ? <><p>{vi ? "Đang tải danh mục…" : "Loading categories…"}</p><Loading locale={locale} rows={4} /></>
      : <form className="admin-panel product-draft" noValidate onSubmit={(event) => void create(event)}><fieldset disabled={busy} className="product-draft-layout">
        <div className="product-draft-category">
          <div>
            <label>{vi ? "Nhóm sản phẩm" : "Product group"}<NativeSelect name="kind" required value={kind}
              aria-invalid={wrong?.field === "kind" || undefined} aria-describedby={wrong?.field === "kind" ? kindError : undefined}
              onChange={(event) => { setKind(event.target.value); setWrong(undefined); }}>
              <option value="" disabled>{vi ? "Chọn nhóm" : "Choose a group"}</option>
              {Object.entries(kinds).map(([value, labels]) => <option key={value} value={value}>{labels[vi ? 0 : 1]}</option>)}
            </NativeSelect></label>
            {wrong?.field === "kind" && <FieldError id={kindError} role={undefined}>{wrong.text}</FieldError>}
          </div>
          <div className="min-w-0">
            <label>{vi ? "Danh mục" : "Category"}<NativeSelect key={kind} name="category" required disabled={!kind} defaultValue=""
              aria-invalid={wrong?.field === "category" || undefined} aria-describedby={wrong?.field === "category" ? categoryError : undefined}
              onChange={() => setWrong(undefined)}>
              <option value="" disabled>{vi ? "Chọn danh mục" : "Choose a category"}</option>
              {eligible.map((row) => <option key={row.code} value={row.code}>{row[vi ? "name_vi" : "name_en"]}</option>)}
            </NativeSelect></label>
            {wrong?.field === "category" && <FieldError id={categoryError} role={undefined}>{wrong.text}</FieldError>}
            {!!kind && !eligible.length && <p>{vi ? "Chưa có danh mục phù hợp." : "No eligible category."}{" "}
              <Link to="/admin/categories">{vi ? "Danh mục" : "Categories"}</Link></p>}
          </div>
        </div>
        <div className="product-draft-content">
          <div className="product-draft-pair">
            {(["vi", "en"] as const).map((language) => <fieldset key={language} className="min-w-0">
              <legend lang={language}>{language === "vi" ? "Tiếng Việt" : "English"}</legend>
              <TextField label={vi ? "Tên" : "Name"} name={`${language}-name`} lang={language} required pattern=".*\S.*" maxLength={180}
                error={wrong?.field === `${language}-name` ? wrong.text : undefined}
                onChange={(event) => { if (language === "vi") setName(event.target.value); setWrong(undefined); }} />
            </fieldset>)}
          </div>
          <TextField name="slug" label={vi ? "Địa chỉ trang" : "Page address"} required maxLength={100} pattern="[a-z0-9]+(-[a-z0-9]+)*" value={slug ?? slugFrom(name)} autoCapitalize="none" spellCheck={false}
            onChange={(event) => { setSlug(event.target.value); setWrong(undefined); }} error={wrong?.field === "slug" ? wrong.text : undefined}
            hint={vi ? "Chữ thường không dấu, số và dấu gạch ngang. Không đổi được sau khi lưu." : "Lowercase letters, digits and hyphens. The address is permanent."} />
        </div>
        <div className="product-draft-extras">
          <div className="mb-3 min-w-0">
            <label className="mb-1!">{vi ? "Thương hiệu" : "Brand"}<NativeSelect name="brand_code" defaultValue="" aria-invalid={wrong?.field === "brand" || undefined} aria-describedby={wrong?.field === "brand" ? `${brandError}-hint ${brandError}` : `${brandError}-hint`}>
              <option value="">{vi ? "Chưa gán" : "Unassigned"}</option>
              {brands.data?.filter((row) => !row.retired).map((row) => <option key={row.code} value={row.code}>{row.name}</option>)}
            </NativeSelect></label>
            <small id={`${brandError}-hint`} className="block text-(--muted)">{brands.error
              ? vi ? "Không tải được thương hiệu. Bạn có thể gán sau khi lưu." : "Could not load the brands. You can assign one after saving."
              : vi ? "Chưa có trong danh sách thì thêm ở trang Thương hiệu & nhãn, rồi gán sau." : "If it is not listed, add it on the Brands & tags page and assign it later."}</small>
            {wrong?.field === "brand" && <FieldError id={brandError} role={undefined}>{wrong.text}</FieldError>}
          </div>
          {tags.data?.some((row) => !row.retired) && <fieldset>
            <legend>{vi ? "Nhãn sản phẩm" : "Product tags"}</legend>
            <div className="catalog-badges">
              {tags.data.filter((row) => !row.retired).map((row) => <label className="catalog-check" key={row.code}>
                <input type="checkbox" name="tags" value={row.code} />
                <span>{row[vi ? "name_vi" : "name_en"]}</span>
              </label>)}
            </div>
          </fieldset>}
        </div>
        <details className="product-draft-descriptions">
          <summary>{vi ? "Mô tả (không bắt buộc)" : "Descriptions (optional)"}</summary>
          <div className="product-draft-pair">
            {(["vi", "en"] as const).map((language) => <label key={language}>
              <span lang={language}>{language === "vi" ? "Tiếng Việt" : "English"}</span>
              <Textarea name={`${language}-description`} lang={language} maxLength={5000} />
            </label>)}
          </div>
        </details>
        <div className="product-draft-save">
          <WaitButton type="submit" busy={busy} error={wrong?.field ? undefined : wrong?.text}>{vi ? "Lưu bản nháp" : "Save draft"}</WaitButton>
        </div>
      </fieldset></form>}
  </>;
}

const fieldWords: Record<SkuField, [string, string]> = {
  sku: ["Mã hàng", "SKU"], size: ["Cỡ", "Size"], colour: ["Màu", "Colour"], price_vnd: ["Giá (₫)", "Price (₫)"], weight_grams: ["Khối lượng (gam)", "Weight (grams)"],
};
const wrongWords = {
  code: ["Dùng từ 2 chữ cái không dấu hoặc số, nối bằng dấu chấm, gạch ngang hoặc gạch dưới.", "Use at least 2 plain letters or digits, joined by dots, hyphens or underscores."],
  price: ["Không đọc được giá này. Ví dụ: 500k, 1,5tr hoặc 1.500.000.", "This is not a price. For example: 500k, 1.5 million or 1,500,000."],
  priceRange: ["Giá phải từ 1.000 ₫ đến 1.000.000.000 ₫.", "The price must be between 1,000 ₫ and 1,000,000,000 ₫."],
  weight: ["Nhập số gam nguyên, từ 1 đến 300.000. Ví dụ: 8500.", "Enter whole grams from 1 to 300,000. For example: 8500."],
  empty: ["Đã có thì sửa được nhưng không bỏ trống được.", "It can change, but it cannot be emptied again."],
  sku_taken: ["Mã này đã có mã hàng khác dùng.", "Another SKU already uses this code."],
  options_taken: ["Sản phẩm này đã có mã hàng cùng cỡ và màu, kể cả khi chỉ khác chữ hoa, dấu hoặc khoảng trắng.", "This product already has a SKU with this size and colour, even if only capitals, accents or spaces differ."],
} satisfies Record<string, [string, string]>;
type SkuError = keyof typeof wrongWords;

function SkuFields({ locale, typed, wrong, onType, fixed }: { locale: Locale; typed: TypedSku; wrong: Partial<Record<SkuField, SkuError>>; onType: (field: SkuField, text: string) => void; fixed?: Sku["fixed"] }) {
  const vi = locale === "vi";
  const at = vi ? 0 : 1;
  const reason = useId();
  const field = (name: SkuField, hint?: string, more?: ComponentProps<typeof Input>) => <TextField key={name} name={name} label={fieldWords[name][at]} value={typed[name]} hint={hint} autoComplete="off"
    error={wrong[name] && wrongWords[wrong[name]][at]} onChange={(event) => onType(name, event.target.value)} {...more} />;
  const locked = { readOnly: !!fixed, className: fixed ? "border-dashed!" : undefined };
  const read = readSku({ ...emptySku, sku: "AB", price_vnd: typed.price_vnd });
  return <>
    {fixed && <p id={reason} className="notice" data-tone="info">{fixed === "sold"
      ? vi ? "Mã, cỡ và màu đã khóa vì mã hàng này đã bán: đơn cũ vẫn cần đúng tên này. Giá và khối lượng vẫn sửa được." : "The code, size and colour are locked because this SKU was sold: past orders still need this name. Price and weight can change."
      : fixed === "pre_owned" ? vi ? "Mã, cỡ và màu đã khóa vì mã hàng này gắn với một chiếc xe cũ đã kiểm tra." : "The code, size and colour are locked because this SKU identifies one inspected pre-owned bike."
      : vi ? "Mã, cỡ và màu đã khóa vì mã hàng này lấy từ dữ liệu của hãng. Giá và khối lượng vẫn sửa được." : "The code, size and colour are locked because this SKU comes from the maker's data. Price and weight can change."}</p>}
    <div role="group" aria-describedby={fixed ? reason : undefined} className="grid gap-x-4 sm:grid-cols-3">
      {field("sku", undefined, { ...locked, required: true, maxLength: 64, autoCapitalize: "characters", spellCheck: false })}
      {field("size", undefined, { ...locked, maxLength: 60 })}
      {field("colour", undefined, { ...locked, maxLength: 60 })}
    </div>
    <div className="grid gap-x-4 sm:grid-cols-2">
      {field("price_vnd", read.values.price_vnd !== null && !read.wrong.price_vnd ? `= ${formatPrice(read.values.price_vnd, locale, "VND")}` : vi ? "Gõ được 500k hoặc 1,5tr." : "You can type 500k or 1.5 million.", { inputMode: "text", maxLength: 24 })}
      {field("weight_grams", typed.weight_grams ? undefined : vi ? "Để trống thì khách chỉ nhận được tại cửa hàng." : "Without it customers can only pick up at a store.", { inputMode: "numeric", maxLength: 9 })}
    </div>
  </>;
}

const takenFields = (code: string | undefined): Partial<Record<SkuField, SkuError>> | undefined =>
  code === "sku_taken" ? { sku: code } : code === "options_taken" ? { size: code } : undefined;

function SkuAdd({ locale, product, startOpen, onSaved }: { locale: Locale; product: Product; startOpen: boolean; onSaved: (skus: Skus) => void }) {
  const vi = locale === "vi";
  const [typed, setTyped] = useState(emptySku);
  const [wrong, setWrong] = useState<Partial<Record<SkuField, SkuError>>>({});
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  // Someone else may have saved the product after this page read it.
  const [seen, setSeen] = useState(0);
  const [open] = useState(startOpen);

  async function add(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const form = event.currentTarget;
    const { values, wrong } = readSku(typed);
    if (Object.keys(wrong).length) return showWrong(form, () => setWrong(wrong));
    setBusy(true);
    setWrong({});
    setProblem("");
    try {
      onSaved(await request<Skus>(`/admin/products/${encodeURIComponent(product.slug)}/skus`, { method: "POST", body: JSON.stringify({ ...values, revision: Math.max(seen, product.revision) }) }));
      saved(vi ? `Đã thêm mã hàng ${values.sku}.` : `SKU ${values.sku} added.`);
      // The next one is often the same thing in another size.
      flushSync(() => { setTyped({ ...typed, sku: "", size: "" }); setBusy(false); });
      form.querySelector("input")?.focus();
    } catch (failure) {
      const code = codeOf(failure);
      const now = code === "product_changed" ? await request<Product>(`/admin/products/${encodeURIComponent(product.slug)}`).catch(() => undefined) : undefined;
      if (now) setSeen(now.revision);
      showWrong(form, () => {
        setBusy(false);
        setWrong(takenFields(code) ?? {});
        setProblem(takenFields(code) ? "" : now ? vi ? "Người khác vừa sửa sản phẩm này. Chỗ bạn gõ vẫn còn; bấm lần nữa để thêm." : "Someone else just edited this product. What you typed is still here; press again to add it." : notSaved(vi));
      });
    }
  }

  return <details id="sku-new" open={open}><summary>{vi ? "Thêm mã hàng" : "Add a SKU"}</summary>
    <form className="mt-3" noValidate onSubmit={(event) => void add(event)}><fieldset disabled={busy}>
      <SkuFields locale={locale} typed={typed} wrong={wrong} onType={(name, text) => { setTyped({ ...typed, [name]: text }); setWrong({ ...wrong, [name]: undefined }); }} />
      <WaitButton type="submit" busy={busy} error={problem}>{vi ? "Thêm mã hàng" : "Add SKU"}</WaitButton>
    </fieldset></form>
  </details>;
}

function SkuEdit({ locale, path, row, onSaved, close }: { locale: Locale; path: string; row: Sku; onSaved: (skus: Skus) => void; close: () => void }) {
  const vi = locale === "vi";
  const at = vi ? 0 : 1;
  // What the form was filled from; the row behind it may move on.
  const [before, setBefore] = useState(row);
  const [typed, setTyped] = useState(() => typedSku(row, locale));
  const [wrong, setWrong] = useState<Partial<Record<SkuField, SkuError>>>({});
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [asking, setAsking] = useState<Partial<SkuValues>>();
  const form = useRef<HTMLFormElement>(null);

  async function send(changes: Partial<SkuValues>, big: boolean) {
    setBusy(true);
    setWrong({});
    setProblem("");
    try {
      onSaved(await request<Skus>(`${path}/${row.id}`, { method: "PATCH", body: JSON.stringify({ ...changes, revision: before.revision, big_change: big }) }));
      saved(vi ? `Đã lưu mã hàng ${changes.sku ?? row.sku}.` : `SKU ${changes.sku ?? row.sku} saved.`);
      close();
    } catch (failure) {
      const code = codeOf(failure);
      const skus = code && !takenFields(code) ? await request<Skus>(path).catch(() => undefined) : undefined;
      const now = skus?.skus.find(({ id }) => id === row.id);
      showWrong(form.current, () => {
        setBusy(false);
        setWrong(takenFields(code) ?? {});
        if (skus && now) {
          const [old, fresh] = [typedSku(before, locale), typedSku(now, locale)];
          const stored = skuFields.filter((name) => old[name] !== fresh[name]).map((name) => `${fieldWords[name][at]}: ${fresh[name] || "—"}`);
          if (now.archived !== before.archived) stored.push(now.archived ? vi ? "đã lưu trữ" : "archived" : vi ? "bán lại" : "back on sale");
          onSaved(skus);
          setBefore(now);
          const { sku, size, colour } = fresh;
          setTyped({ ...keepTyped(typed, old, fresh), ...now.fixed && { sku, size, colour } });
          setProblem(code === "sku_fixed" ? vi ? "Mã hàng này vừa được bán, nên mã, cỡ và màu không đổi được nữa." : "This SKU was just sold, so its code, size and colour can no longer change." : `${vi ? "Người khác vừa lưu mã hàng này trước bạn." : "Someone else saved this SKU before you."}${stored.length ? ` ${vi ? "Đang lưu là" : "Stored now"}: ${stored.join(", ")}.` : ""} ${
            vi ? "Chỗ bạn gõ vẫn còn. Kiểm tra lại rồi bấm Lưu nếu vẫn muốn đổi." : "What you typed is still here. Check it, then press Save if you still want the change."}`);
        } else setProblem(takenFields(code) ? "" : notSaved(vi));
      });
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const { values, wrong } = readSku(typed, before);
    // A locked code may be older than today's rule for codes.
    if (before.fixed) { values.sku = before.sku.toUpperCase(); delete wrong.sku; }
    if (Object.keys(wrong).length) return showWrong(event.currentTarget, () => setWrong(wrong));
    const changes = skuChanges(before, values);
    if (!Object.keys(changes).length) return close();
    if (bigPriceChange(before.price_vnd, changes.price_vnd)) return setAsking(changes);
    void send(changes, false);
  }

  const price = (value: number | null | undefined) => formatPrice(value ?? 0, locale, "VND");
  const more = (asking?.price_vnd ?? 0) > (before.price_vnd ?? 0);
  return <form ref={form} className="mt-3" noValidate aria-label={`${vi ? "Sửa" : "Edit"} ${row.sku}`} onSubmit={submit}>
    <fieldset disabled={busy}>
      <SkuFields locale={locale} typed={typed} wrong={wrong} fixed={before.fixed} onType={(name, text) => { setTyped({ ...typed, [name]: text }); setWrong({ ...wrong, [name]: undefined }); }} />
      <div className="flex flex-wrap gap-2">
        <WaitButton type="submit" busy={busy}>{vi ? "Lưu" : "Save"}</WaitButton>
        <Button type="button" variant="outline" onClick={close}>{vi ? "Hủy" : "Cancel"}</Button>
      </div>
      {problem && <p role="alert" className="mt-3!">{problem}</p>}
    </fieldset>
    <AlertDialog open={!!asking} onOpenChange={(open) => { if (!open) setAsking(undefined); }}>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>{vi ? `Đổi giá ${row.sku}?` : `Change the price of ${row.sku}?`}</AlertDialogTitle>
          <AlertDialogDescription>
            <span className="block">{vi ? "Giá cũ" : "Old price"}: <strong>{price(before.price_vnd)}</strong></span>
            <span className="block">{vi ? "Giá mới" : "New price"}: <strong>{price(asking?.price_vnd)}</strong></span>
            <span className="mt-2 block">{vi ? `Giá ${more ? "tăng" : "giảm"} hơn 50%. Đơn đã đặt giữ giá cũ.` : `The price ${more ? "rises" : "falls"} by more than 50%. Orders already placed keep the old price.`}</span>
          </AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>{vi ? "Sửa lại giá" : "Correct the price"}</AlertDialogCancel>
          <AlertDialogAction type="button" onClick={() => { const changes = asking!; setAsking(undefined); void send(changes, true); }}>{vi ? "Đổi giá" : "Change price"}</AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  </form>;
}

function SkuRow({ locale, path, row, onSaved }: { locale: Locale; path: string; row: Sku; onSaved: (skus: Skus) => void }) {
  const vi = locale === "vi";
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const edit = useRef<HTMLButtonElement>(null);

  async function archive(archived: boolean) {
    setBusy(true);
    setProblem("");
    try {
      onSaved(await request<Skus>(`${path}/${row.id}`, { method: "PATCH", body: JSON.stringify({ archived, revision: row.revision }) }));
      saved(archived ? vi ? `Đã lưu trữ mã hàng ${row.sku}.` : `SKU ${row.sku} archived.` : vi ? `Mã hàng ${row.sku} bán lại.` : `SKU ${row.sku} is back on sale.`);
    } catch (failure) {
      const code = codeOf(failure);
      if (code === "sku_changed") await request<Skus>(path).then(onSaved, () => undefined);
      setProblem(code === "last_sku" ? vi ? "Đây là mã hàng cuối đang bán. Muốn ngừng bán, hãy đổi trạng thái sản phẩm thành Đã lưu trữ." : "This is the last SKU on sale. To stop selling, set the status of the product to Archived."
        : code === "sku_changed" ? vi ? "Người khác vừa sửa mã hàng này. Xem lại rồi thử lần nữa." : "Someone else just edited this SKU. Check it and try again."
        : vi ? "Chưa lưu được. Hãy thử lại." : "Could not save. Try again.");
    } finally {
      setBusy(false);
    }
  }

  const facts = [row.size && `${vi ? "Cỡ" : "Size"} ${row.size}`, row.colour, row.weight_grams !== null && `${row.weight_grams.toLocaleString(locale)} g`].filter(Boolean).join(" · ");
  return <li className="py-3">
    <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
      <div className="min-w-0 wrap-anywhere">
        <strong>{row.sku}</strong>{row.archived && <span className="text-(--muted)"> · {vi ? "Đã lưu trữ" : "Archived"}</span>}
        {facts && <small className="block text-(--muted)">{facts}</small>}
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <span className="me-2 tabular-nums">{row.price_vnd === null ? vi ? "Chưa có giá" : "No price yet" : formatPrice(row.price_vnd, locale, "VND")}</span>
        {!open && <>
          <Button ref={edit} type="button" variant="outline" disabled={busy} onClick={() => { setProblem(""); setOpen(true); }}>{vi ? "Sửa" : "Edit"}<span className="sr-only"> {row.sku}</span></Button>
          {row.archived ? <Button type="button" variant="outline" disabled={busy} onClick={() => void archive(false)}>{vi ? "Bán lại" : "Sell again"}<span className="sr-only"> {row.sku}</span></Button>
            : <ConfirmButton locale={locale} disabled={busy} label={vi ? "Lưu trữ" : "Archive"} of={row.sku} title={vi ? `Lưu trữ mã hàng ${row.sku}?` : `Archive SKU ${row.sku}?`}
              text={vi ? "Khách không mua được mã hàng này nữa. Đơn cũ và tồn kho giữ nguyên, và bạn bán lại được bất cứ lúc nào." : "Customers can no longer buy this SKU. Past orders and stock stay, and you can sell it again at any time."} onConfirm={() => void archive(true)} />}
        </>}
      </div>
    </div>
    {problem && <p role="alert" className="mt-2">{problem}</p>}
    {open && <SkuEdit locale={locale} path={path} row={row} onSaved={onSaved} close={() => { flushSync(() => setOpen(false)); edit.current?.focus(); }} />}
  </li>;
}

/** What a product still needs before it goes on sale, and its SKUs. The publish button sends the form of the page, so nothing typed there is lost. */
export function ProductSale({ locale, product, form, busy, error, noPhoto, answerNoPhoto, onStock }: {
  locale: Locale; product: Product; form: string; busy: boolean; error?: string;
  noPhoto: boolean; answerNoPhoto: (publish: boolean) => void; onStock: () => void;
}) {
  const vi = locale === "vi";
  const page = `/admin/products/${encodeURIComponent(product.slug)}`;
  const path = `${page}/skus`;
  const { data, error: unread, setData } = useAdminData<Skus>(`${path}?v=${product.revision}`);
  if (unread) return <p role="alert">{vi ? "Không tải được mã hàng. Hãy tải lại trang." : "Could not load the SKUs. Reload the page."}</p>;
  if (!data) return <Loading locale={locale} rows={3} />;
  const active = product.lifecycle === "active";
  const update = (skus: Skus) => { setData(skus); onStock(); };
  const lacks = (what: Missing) => data.missing.includes(what);
  const steps: [Missing, string, string, ReactNode][] = [
    ["names", vi ? "Tên tiếng Việt và tiếng Anh" : "Names in Vietnamese and English", `#${form}`, vi ? "Điền tên" : "Fill in the names"],
    ["category", vi ? "Danh mục đang dùng" : "A category in use", `#${form}`, vi ? "Chọn danh mục khác" : "Choose another category"],
    ["sku", vi ? "Mã hàng" : "A SKU", "#sku-new", vi ? "Thêm mã hàng" : "Add a SKU"],
    ["price", vi ? "Giá bán" : "A price", lacks("sku") ? "#sku-new" : "#skus", vi ? "Nhập giá" : "Enter a price"],
  ];
  const ready = !steps.some(([what]) => lacks(what));
  const step = (what: Missing, name: string, way: ReactNode) => <li key={what} className="flex items-center gap-2">
    {lacks(what) ? <CircleIcon aria-hidden="true" className="size-4 shrink-0" /> : <CheckIcon aria-hidden="true" className="size-4 shrink-0" />}
    <span className="min-w-0">{name}: {lacks(what) ? way : vi ? "đã có" : "done"}</span>
  </li>;
  return <div className="mb-4 grid gap-4">
    <section className="admin-panel" aria-labelledby="sale-title">
      <h2 id="sale-title">{active ? vi ? "Đang bán" : "On sale" : vi ? "Đăng bán" : "Publish"}</h2>
      {active ? <>
        <p>{vi ? "Khách đang thấy sản phẩm này. Muốn ngừng bán, đổi trạng thái bên dưới thành Đã lưu trữ." : "Customers see this product. To stop selling it, set the status below to Archived."}</p>
        {!product.stock.some(({ available }) => available > 0) && <p>{vi ? "Kho chưa có hàng nên khách chưa mua được." : "Nothing is in stock, so customers cannot buy it yet."} <Link className="link" to="/admin/stock">{vi ? "Nhập kho" : "Receive stock"}</Link></p>}
        {lacks("photo") && <p>{vi ? "Chưa có ảnh. Trang của khách cũng ghi như vậy." : "There is no photo yet. The customer's page says so too."} <Link className="link" to={`${page}/photos`}>{vi ? "Thêm ảnh" : "Add photos"}</Link></p>}
        <Link className="link" to={`/${product.kind === "bike" ? "bikes" : "gear"}/${encodeURIComponent(product.slug)}`}>{vi ? "Xem trong cửa hàng" : "View in the shop"} ↗</Link>
      </> : <>
        <p>{product.lifecycle === "archived" ? vi ? "Đã lưu trữ: khách không còn thấy sản phẩm này. Đơn cũ giữ nguyên." : "Archived: customers no longer see this product. Past orders stay as they were."
          : vi ? "Bản nháp: khách chưa thấy sản phẩm này." : "Draft: customers do not see this product yet."}</p>
        <ul className="mb-3 grid list-none gap-1 p-0">
          {steps.map(([what, name, to, way]) => step(what, name, <a className="link" href={to}>{way}</a>))}
          {step("photo", vi ? "Ảnh" : "Photo", <>{vi ? "chưa có ảnh" : "no photo yet"}. <Link className="link" to={`${page}/photos`}>{vi ? "Thêm ảnh" : "Add photos"}</Link></>)}
        </ul>
        {ready ? <WaitButton type="submit" form={form} name="publish" value="1" busy={busy} error={error}>{product.lifecycle === "archived" ? vi ? "Đăng bán lại" : "Publish again" : vi ? "Đăng bán" : "Publish"}</WaitButton>
          : <p>{vi ? "Khi đủ các mục trên, nút Đăng bán hiện ở đây." : "The publish button appears here once everything above is done. A photo can follow later."}</p>}
      </>}
    </section>
    <section className="admin-panel" id="skus" aria-labelledby="skus-title">
      <h2 id="skus-title">{vi ? "Mã hàng và giá" : "SKUs and prices"}</h2>
      <p>{vi ? "Giá mới áp dụng cho đơn đặt từ lúc lưu. Đơn đã đặt giữ giá cũ." : "A new price counts for orders placed after you save it. Orders already placed keep the old price."}</p>
      {data.skus.length ? <ul className="list-none divide-y divide-(--line) p-0">{data.skus.map((row) => <SkuRow key={row.id} locale={locale} path={path} row={row} onSaved={update} />)}</ul>
        : <p>{vi ? "Chưa có mã hàng nào." : "No SKUs yet."}</p>}
      <SkuAdd locale={locale} product={product} startOpen={lacks("sku")} onSaved={update} />
    </section>
    <AlertDialog open={noPhoto} onOpenChange={(open) => { if (!open) answerNoPhoto(false); }}>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>{vi ? "Đăng bán khi chưa có ảnh?" : "Publish without a photo?"}</AlertDialogTitle>
          <AlertDialogDescription>{vi ? "Khách vẫn mua được, và trang sản phẩm ghi rõ là chưa có ảnh. Bạn thêm ảnh sau cũng được." : "Customers can buy it, and the product page says that there is no photo yet. You can add photos later."}</AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>{vi ? "Chưa đăng" : "Not yet"}</AlertDialogCancel>
          <AlertDialogAction type="button" onClick={() => answerNoPhoto(true)}>{vi ? "Đăng, ghi chưa có ảnh" : "Publish without a photo"}</AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  </div>;
}
