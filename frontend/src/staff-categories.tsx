import { useState, type FormEvent } from "react";
import type { Locale } from "./api";
import { Input } from "./components/ui/input";
import { request, RequestError, useAdminData } from "./staff-request";
import { Loading, Nothing, WaitButton } from "./states";
import { saved } from "./staff-saved";

export type Category = { code: string; name_vi: string; name_en: string; retired: boolean; kinds: string[] };

export function StaffCategories({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const { data, error, setData } = useAdminData<Category[]>("/admin/categories");
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("");
  const nameVi = vi ? "Tên tiếng Việt" : "Vietnamese name";
  const nameEn = vi ? "Tên tiếng Anh" : "English name";

  async function mutate(method: string, path: string, body?: object) {
    if (!data || busy) return false;
    setBusy(true);
    setStatus("");
    try {
      const next = await request<Category>(path, { method, body: body ? JSON.stringify(body) : undefined });
      setData([...data.filter(({ code }) => code !== next.code), next].sort((left, right) => Number(left.retired) - Number(right.retired) || left.code.localeCompare(right.code)));
      saved(vi ? "Đã lưu danh mục." : "Category saved.");
      return true;
    } catch (failure) {
      setStatus(failure instanceof RequestError && failure.status === 409
        ? (vi ? "Mã danh mục đã tồn tại." : "Category code already exists.")
        : (vi ? "Không thể lưu danh mục." : "Could not save the category."));
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function save(event: FormEvent<HTMLFormElement>, code?: string) {
    event.preventDefault();
    const form = event.currentTarget;
    const fields = new FormData(form);
    const names = { name_vi: fields.get("name_vi"), name_en: fields.get("name_en") };
    if (code) await mutate("PATCH", `/admin/categories/${encodeURIComponent(code)}`, names);
    else if (await mutate("POST", "/admin/categories", { code: fields.get("code"), ...names })) form.reset();
  }

  return <>
    <h1>{vi ? "Danh mục sản phẩm" : "Product categories"}</h1>
    <p>{vi ? "Ngừng dùng sẽ ẩn danh mục khỏi bộ lọc và giữ nguyên các sản phẩm đã gán." : "Retiring hides the category from filters and keeps existing product assignments."}</p>
    <form className="admin-panel mb-3" onSubmit={(event) => void save(event)}>
      <h2>{vi ? "Thêm danh mục" : "Add category"}</h2>
      <fieldset disabled={busy || !data}>
        <label>{vi ? "Mã danh mục (ví dụ: xe-gap)" : "Category code (e.g. folding-bikes)"}<Input name="code" required maxLength={80} pattern="[a-z0-9]+(?:-[a-z0-9]+)*" /></label>
        <label>{nameVi}<Input name="name_vi" required maxLength={180} /></label>
        <label>{nameEn}<Input name="name_en" required maxLength={180} /></label>
        <WaitButton type="submit" busy={busy} error={status}>{vi ? "Thêm danh mục" : "Add category"}</WaitButton>
      </fieldset>
    </form>
    {error ? <p role="alert">{vi ? "Không tải được danh mục." : "Could not load categories."}</p>
      : !data ? <Loading locale={locale} rows={6} />
      : !data.length ? <Nothing next={vi ? "Thêm danh mục đầu tiên ở biểu mẫu trên." : "Add the first one in the form above."}>{vi ? "Chưa có danh mục." : "No categories yet."}</Nothing>
      : <div className="grid gap-3 lg:grid-cols-2">{data.map((row) => <form className="admin-panel wrap-anywhere" aria-label={row.code} key={row.code} onSubmit={(event) => void save(event, row.code)}>
        <h2>{row[vi ? "name_vi" : "name_en"]}</h2>
        <p>{row.code}{row.retired && (vi ? " · Đã ngừng dùng" : " · Retired")}</p>
        <fieldset disabled={busy}>
          <label>{nameVi}<Input name="name_vi" key={row.name_vi} required maxLength={180} defaultValue={row.name_vi} /></label>
          <label>{nameEn}<Input name="name_en" key={row.name_en} required maxLength={180} defaultValue={row.name_en} /></label>
          <div className="flex flex-wrap gap-2">
            <WaitButton type="submit" busy={busy} error={status}>{vi ? "Lưu tên" : "Save names"}</WaitButton>
            {!row.retired && <WaitButton variant="outline" type="button" busy={busy} error={status} onClick={() => void mutate("POST", `/admin/categories/${encodeURIComponent(row.code)}/retire`)}>{vi ? "Ngừng dùng" : "Retire"}</WaitButton>}
          </div>
        </fieldset>
      </form>)}</div>}
  </>;
}
