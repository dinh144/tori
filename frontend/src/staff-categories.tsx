import { useState, type FormEvent } from "react";
import type { Locale } from "./api";
import { AddButton, Directory, matches, StateBadge, useDirectory } from "./admin-directory";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { request, RequestError, useAdminData } from "./staff-request";
import { ErrorState, Loading, Nothing, PageHeader, WaitButton } from "./states";
import { saved } from "./staff-saved";

export type Category = { code: string; name_vi: string; name_en: string; retired: boolean; kinds: string[] };

export function StaffCategories({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const [version, setVersion] = useState(0);
  const { data, error, refreshing, setData } = useAdminData<Category[]>(`/admin/categories?v=${version}`);
  const directory = useDirectory(locale);
  const [search, setSearch] = useState("");
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("");
  const nameVi = vi ? "Tên tiếng Việt" : "Vietnamese name";
  const nameEn = vi ? "Tên tiếng Anh" : "English name";

  async function mutate(method: string, path: string, body?: object) {
    if (!data || busy) return;
    setBusy(true);
    setStatus("");
    try {
      const next = await request<Category>(path, { method, body: body ? JSON.stringify(body) : undefined });
      const show = () => setData([...data.filter(({ code }) => code !== next.code), next].sort((left, right) => Number(left.retired) - Number(right.retired) || left.code.localeCompare(right.code)));
      // Adding and retiring both take away the button that had the focus.
      if (method === "POST") directory.openWith(next.code, () => { show(); if (path === "/admin/categories") setSearch(""); });
      else show();
      saved(vi ? "Đã lưu danh mục." : "Category saved.");
    } catch (failure) {
      setStatus(failure instanceof RequestError && failure.status === 409
        ? (vi ? "Mã danh mục đã tồn tại." : "Category code already exists.")
        : (vi ? "Chưa lưu được danh mục. Kiểm tra mã và tên." : "Couldn’t save the category. Check the code and names."));
    } finally {
      setBusy(false);
    }
  }

  async function save(event: FormEvent<HTMLFormElement>, code?: string) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    const names = { name_vi: fields.get("name_vi"), name_en: fields.get("name_en") };
    if (code) await mutate("PATCH", `/admin/categories/${encodeURIComponent(code)}`, names);
    else await mutate("POST", "/admin/categories", { code: fields.get("code"), ...names });
  }

  const visible = data?.filter((row) => row.code === directory.open || matches(search, row.code, row.name_vi, row.name_en)) ?? [];

  return <div className="directory-page">
    <PageHeader title={vi ? "Danh mục sản phẩm" : "Product categories"}
      action={data && <AddButton directory={directory}>{vi ? "Thêm danh mục" : "Add category"}</AddButton>} />
    {error ? <ErrorState title={vi ? "Không tải được danh mục." : "Could not load categories."}
      action={<Button loading={refreshing} onClick={() => setVersion((current) => current + 1)}>{vi ? "Thử lại" : "Retry"}</Button>} />
      : !data ? <Loading locale={locale} rows={6} />
      : <>
        {data.length > 0 && <div className="directory-filter">
          <label>{vi ? "Tìm danh mục" : "Find a category"}<Input type="search" value={search} maxLength={180} placeholder={vi ? "Mã hoặc tên" : "Code or name"} onChange={(event) => setSearch(event.target.value)} /></label>
        </div>}
        <Directory directory={directory} rows={visible}
          heads={vi ? ["Tên tiếng Việt", "Tên tiếng Anh", "Mã", "Trạng thái"] : ["English name", "Vietnamese name", "Code", "Status"]}
          cells={(row) => <>
            <span>{vi ? row.name_vi : row.name_en}</span>
            <span lang={vi ? "en" : "vi"}>{vi ? row.name_en : row.name_vi}</span>
            <span>{row.code}</span>
            <StateBadge retired={row.retired} vi={vi} />
          </>}
          empty={data.length
            ? <Nothing next={<Button variant="outline" onClick={() => setSearch("")}>{vi ? "Xóa tìm kiếm" : "Clear search"}</Button>}>{vi ? "Không có danh mục phù hợp." : "No matching categories."}</Nothing>
            : <Nothing next={vi ? "Chọn “Thêm danh mục” để tạo danh mục đầu tiên." : "Choose “Add category” to create the first one."}>{vi ? "Chưa có danh mục." : "No categories yet."}</Nothing>}
          create={<form className="admin-panel" onSubmit={(event) => void save(event)}>
            <h2>{vi ? "Thêm danh mục" : "Add category"}</h2>
            <fieldset disabled={busy}>
              <label>{vi ? "Mã danh mục (ví dụ: xe-gap)" : "Category code (e.g. folding-bikes)"}<Input name="code" autoFocus required maxLength={80} pattern="[a-z0-9]+(?:-[a-z0-9]+)*" /></label>
              <label>{nameVi}<Input name="name_vi" required maxLength={180} /></label>
              <label>{nameEn}<Input name="name_en" required maxLength={180} /></label>
              <div className="directory-actions">
                <WaitButton type="submit" busy={busy} error={status}>{vi ? "Thêm danh mục" : "Add category"}</WaitButton>
                <Button type="button" variant="ghost" onClick={directory.close}>{vi ? "Hủy" : "Cancel"}</Button>
              </div>
            </fieldset>
          </form>}
          editor={(row) => <form className="admin-panel" aria-label={row.code} onSubmit={(event) => void save(event, row.code)}>
            <h2>{row[vi ? "name_vi" : "name_en"]}</h2>
            <p>{row.code}{row.retired && (vi ? " · Đã ngừng dùng" : " · Retired")}</p>
            <fieldset disabled={busy}>
              <label>{nameVi}<Input name="name_vi" key={row.name_vi} required maxLength={180} defaultValue={row.name_vi} /></label>
              <label>{nameEn}<Input name="name_en" key={row.name_en} required maxLength={180} defaultValue={row.name_en} /></label>
              <div className="directory-actions">
                <WaitButton type="submit" busy={busy} error={status}>{vi ? "Lưu tên" : "Save names"}</WaitButton>
                <Button type="button" variant="ghost" onClick={directory.close}>{vi ? "Đóng" : "Close"}</Button>
              </div>
              {!row.retired && <div className="directory-more">
                <p>{vi ? "Ngừng dùng sẽ ẩn danh mục khỏi bộ lọc và giữ nguyên các sản phẩm đã gán." : "Retiring hides the category from filters and keeps existing product assignments."}</p>
                <WaitButton variant="outline" type="button" busy={busy} error={status} onClick={() => void mutate("POST", `/admin/categories/${encodeURIComponent(row.code)}/retire`)}>{vi ? "Ngừng dùng" : "Retire"}</WaitButton>
              </div>}
            </fieldset>
          </form>} />
      </>}
  </div>;
}
