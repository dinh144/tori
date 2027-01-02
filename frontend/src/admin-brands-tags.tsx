import { useId, useState, type FormEvent } from "react";
import { flushSync } from "react-dom";
import { AddButton, Directory, matches, StateBadge, useDirectory } from "./admin-directory";
import type { Locale } from "./api";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { NativeSelect } from "./components/ui/native-select";
import { ConfirmButton } from "./confirm-button";
import { request, RequestError, useAdminData } from "./staff-request";
import { saved } from "./staff-saved";
import { ErrorState, Loading, Nothing, PageHeader, WaitButton } from "./states";
import { ViewTabs } from "./view-tabs";

export type Brand = {
  code: string;
  name: string;
  retired: boolean;
  revision: number;
  product_count: number;
};

export type Tag = {
  code: string;
  name_vi: string;
  name_en: string;
  retired: boolean;
  revision: number;
  product_count: number;
};

type StatusFilter = "all" | "active" | "retired";
const CODE_PATTERN = "[a-z0-9]+(?:-[a-z0-9]+)*";

function sortBrands(rows: Brand[]): Brand[] {
  return [...rows].sort((a, b) => Number(a.retired) - Number(b.retired) || a.code.localeCompare(b.code));
}

function sortTags(rows: Tag[]): Tag[] {
  return [...rows].sort((a, b) => Number(a.retired) - Number(b.retired) || a.code.localeCompare(b.code));
}

const products = (count: number, vi: boolean) => `${count} ${vi ? "sản phẩm" : count === 1 ? "product" : "products"}`;

/** Retire, use again and delete: kept apart from the names. An entry that products use cannot be deleted, and the server checks it again. */
function EntryActions({ row, name, vi, busy, retireText, toggle, remove }: {
  row: Brand | Tag; name: string; vi: boolean; busy: boolean; retireText: string; toggle: () => void; remove: () => void;
}) {
  const used = row.product_count > 0;
  return <div className="directory-more">
    <div className="directory-actions">
      {row.retired
        ? <Button type="button" variant="outline" disabled={busy} onClick={toggle}>{vi ? "Dùng lại" : "Reactivate"}</Button>
        : <ConfirmButton locale={vi ? "vi" : "en"} label={vi ? "Ngừng dùng" : "Retire"} title={vi ? `Ngừng dùng ${name}?` : `Retire ${name}?`} text={retireText} disabled={busy} onConfirm={toggle} />}
      <ConfirmButton locale={vi ? "vi" : "en"} label={vi ? "Xóa" : "Delete"} title={vi ? `Xóa ${name}?` : `Delete ${name}?`}
        text={vi ? "Mục này sẽ bị xóa hẳn." : "This entry will be gone for good."} disabled={busy || used} onConfirm={remove} />
    </div>
    {used && <p className="service-table-sub">{vi ? `${products(row.product_count, vi)} đang dùng mục này. Không thể xóa.` : `${products(row.product_count, vi)} ${row.product_count === 1 ? "uses" : "use"} this entry. It cannot be deleted.`}</p>}
  </div>;
}

function BrandCard({
  row,
  vi,
  busy,
  onMutate,
  onClose,
  onRemoved,
}: {
  row: Brand;
  vi: boolean;
  busy: boolean;
  onMutate: (work: () => Promise<string | null>) => Promise<void>;
  onClose: () => void;
  onRemoved: () => void;
}) {
  const [name, setName] = useState(row.name);
  const [syncedRev, setSyncedRev] = useState(row.revision);
  const [cardError, setCardError] = useState("");
  const [wrongName, setWrongName] = useState(false);
  const problem = useId();
  if (row.revision !== syncedRev) {
    setSyncedRev(row.revision);
    setName(row.name);
  }

  async function run(fn: () => Promise<string | null>) {
    setCardError("");
    setWrongName(false);
    await onMutate(async () => {
      const err = await fn();
      if (err) setCardError(err);
      return err;
    });
  }

  function handleSave(event: FormEvent) {
    event.preventDefault();
    const trimmed = name.trim();
    if (!trimmed) {
      setWrongName(true);
      setCardError(vi ? "Vui lòng nhập tên thương hiệu." : "Please enter a brand name.");
      return;
    }
    void run(() => renameBrand(row, trimmed));
  }

  async function renameBrand(target: Brand, nextName: string): Promise<string | null> {
    try {
      await request<Brand>(`/admin/brands/${encodeURIComponent(target.code)}`, {
        method: "PATCH",
        body: JSON.stringify({ name: nextName, revision: target.revision }),
      });
      saved(vi ? "Đã lưu thương hiệu." : "Brand saved.");
      return null;
    } catch (failure) {
      if (failure instanceof RequestError) {
        if (failure.code === "brand_name_exists") {
          setWrongName(true);
          return vi ? "Tên thương hiệu này đã tồn tại." : "This brand name already exists.";
        }
        if (failure.code === "brand_changed") {
          return vi
            ? "Thương hiệu vừa được sửa ở nơi khác. Đã tải lại bản mới nhất."
            : "This brand changed elsewhere. Reloaded the latest version.";
        }
      }
      return vi ? "Không thể lưu thương hiệu." : "Could not save the brand.";
    }
  }

  async function toggleRetire(): Promise<string | null> {
    const action = row.retired ? "reactivate" : "retire";
    try {
      await request<Brand>(`/admin/brands/${encodeURIComponent(row.code)}/${action}`, {
        method: "POST",
      });
      saved(
        row.retired
          ? (vi ? "Đã kích hoạt lại thương hiệu." : "Brand reactivated.")
          : (vi ? "Đã ngừng dùng thương hiệu." : "Brand retired."),
      );
      return null;
    } catch {
      return vi ? "Không thể đổi trạng thái thương hiệu." : "Could not update brand status.";
    }
  }

  async function handleDelete(): Promise<string | null> {
    try {
      await request<void>(`/admin/brands/${encodeURIComponent(row.code)}`, {
        method: "DELETE",
      });
      saved(vi ? "Đã xóa thương hiệu." : "Brand deleted.");
      onRemoved();
      return null;
    } catch (failure) {
      if (failure instanceof RequestError && failure.code === "brand_in_use") {
        const count = Number(failure.detail?.product_count ?? row.product_count);
        return vi
          ? `Không thể xóa vì đang có ${count} sản phẩm sử dụng thương hiệu này. Hãy dùng "Ngừng dùng" thay vì xóa.`
          : `Cannot delete because ${count} ${count === 1 ? "product uses" : "products use"} this brand. Use "Retire" instead.`;
      }
      return vi ? "Không thể xóa thương hiệu." : "Could not delete the brand.";
    }
  }

  return (
    <form className="admin-panel wrap-anywhere" aria-label={row.code} data-brand-card={row.code} onSubmit={handleSave}>
      <h2>{row.name}</h2>
      <p className="service-table-sub">{row.code} · {row.retired ? (vi ? "Đã ngừng dùng" : "Retired") : (vi ? "Đang dùng" : "Active")} · {products(row.product_count, vi)}</p>
      <fieldset disabled={busy}>
        <label>
          {vi ? "Tên thương hiệu" : "Brand name"}
          <Input name="name" value={name} aria-invalid={wrongName || undefined} aria-describedby={wrongName ? problem : undefined} required maxLength={180} onChange={(e) => setName(e.target.value)} />
        </label>
        {cardError && <p id={problem} role="alert" className="notice">{cardError}</p>}
        <div className="directory-actions">
          <WaitButton type="submit" busy={busy}>{vi ? "Lưu tên" : "Save name"}</WaitButton>
          <Button type="button" variant="ghost" onClick={onClose}>{vi ? "Đóng" : "Close"}</Button>
        </div>
        <EntryActions row={row} name={row.name} vi={vi} busy={busy} toggle={() => void run(toggleRetire)} remove={() => void run(handleDelete)}
          retireText={vi ? "Tên thương hiệu sẽ ẩn trên trang sản phẩm và trong bộ lọc của cửa hàng. Sản phẩm đang có vẫn giữ thương hiệu này, nhưng không gắn thêm được cho sản phẩm khác." : "Its name is hidden on product pages and in the shop's filters. Products that have it keep it, but it cannot be added to others."} />
      </fieldset>
    </form>
  );
}

function TagCard({
  row,
  vi,
  busy,
  onMutate,
  onClose,
  onRemoved,
}: {
  row: Tag;
  vi: boolean;
  busy: boolean;
  onMutate: (work: () => Promise<string | null>) => Promise<void>;
  onClose: () => void;
  onRemoved: () => void;
}) {
  const [nameVi, setNameVi] = useState(row.name_vi);
  const [nameEn, setNameEn] = useState(row.name_en);
  const [syncedRev, setSyncedRev] = useState(row.revision);
  const [cardError, setCardError] = useState("");
  if (row.revision !== syncedRev) {
    setSyncedRev(row.revision);
    setNameVi(row.name_vi);
    setNameEn(row.name_en);
  }

  async function run(fn: () => Promise<string | null>) {
    setCardError("");
    await onMutate(async () => {
      const err = await fn();
      if (err) setCardError(err);
      return err;
    });
  }

  function handleSave(event: FormEvent) {
    event.preventDefault();
    if (!nameVi.trim() || !nameEn.trim()) {
      setCardError(vi ? "Vui lòng nhập đầy đủ tên tiếng Việt và tiếng Anh." : "Enter both Vietnamese and English names.");
      return;
    }
    void run(async () => {
      try {
        await request<Tag>(`/admin/tags/${encodeURIComponent(row.code)}`, {
          method: "PATCH",
          body: JSON.stringify({ name_vi: nameVi.trim(), name_en: nameEn.trim(), revision: row.revision }),
        });
        saved(vi ? "Đã lưu nhãn." : "Tag saved.");
        return null;
      } catch (failure) {
        if (failure instanceof RequestError && failure.code === "tag_changed") {
          return vi
            ? "Nhãn vừa được sửa ở nơi khác. Đã tải lại bản mới nhất."
            : "This tag changed elsewhere. Reloaded the latest version.";
        }
        return vi ? "Không thể lưu nhãn." : "Could not save the tag.";
      }
    });
  }

  async function toggleRetire(): Promise<string | null> {
    const action = row.retired ? "reactivate" : "retire";
    try {
      await request<Tag>(`/admin/tags/${encodeURIComponent(row.code)}/${action}`, {
        method: "POST",
      });
      saved(
        row.retired
          ? (vi ? "Đã kích hoạt lại nhãn." : "Tag reactivated.")
          : (vi ? "Đã ngừng dùng nhãn." : "Tag retired."),
      );
      return null;
    } catch {
      return vi ? "Không thể đổi trạng thái nhãn." : "Could not update tag status.";
    }
  }

  async function handleDelete(): Promise<string | null> {
    try {
      await request<void>(`/admin/tags/${encodeURIComponent(row.code)}`, {
        method: "DELETE",
      });
      saved(vi ? "Đã xóa nhãn." : "Tag deleted.");
      onRemoved();
      return null;
    } catch (failure) {
      if (failure instanceof RequestError && failure.code === "tag_in_use") {
        const count = Number(failure.detail?.product_count ?? row.product_count);
        return vi
          ? `Không thể xóa vì đang có ${count} sản phẩm gắn nhãn này. Hãy dùng "Ngừng dùng" thay vì xóa.`
          : `Cannot delete because ${count} ${count === 1 ? "product uses" : "products use"} this tag. Use "Retire" instead.`;
      }
      return vi ? "Không thể xóa nhãn." : "Could not delete the tag.";
    }
  }

  return (
    <form className="admin-panel wrap-anywhere" aria-label={row.code} data-tag-card={row.code} onSubmit={handleSave}>
      <h2>{vi ? row.name_vi : row.name_en}</h2>
      <p className="service-table-sub">{row.code} · {row.retired ? (vi ? "Đã ngừng dùng" : "Retired") : (vi ? "Đang dùng" : "Active")} · {products(row.product_count, vi)}</p>
      <fieldset disabled={busy}>
        <label>
          {vi ? "Tên tiếng Việt" : "Vietnamese name"}
          <Input name="name_vi" value={nameVi} required maxLength={180} onChange={(e) => setNameVi(e.target.value)} />
        </label>
        <label>
          {vi ? "Tên tiếng Anh" : "English name"}
          <Input name="name_en" value={nameEn} required maxLength={180} onChange={(e) => setNameEn(e.target.value)} />
        </label>
        {cardError && <p role="alert" className="notice">{cardError}</p>}
        <div className="directory-actions">
          <WaitButton type="submit" busy={busy}>{vi ? "Lưu tên" : "Save names"}</WaitButton>
          <Button type="button" variant="ghost" onClick={onClose}>{vi ? "Đóng" : "Close"}</Button>
        </div>
        <EntryActions row={row} name={vi ? row.name_vi : row.name_en} vi={vi} busy={busy} toggle={() => void run(toggleRetire)} remove={() => void run(handleDelete)}
          retireText={vi ? "Sản phẩm đang có vẫn giữ nhãn này, nhưng không gắn thêm được cho sản phẩm khác." : "Products that have this tag keep it, but it cannot be added to others."} />
      </fieldset>
    </form>
  );
}

export function AdminBrandsTags({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const [tab, setTab] = useState<"brands" | "tags">("brands");
  const [version, setVersion] = useState(0);
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState<StatusFilter>("all");
  const [busy, setBusy] = useState(false);
  const [createError, setCreateError] = useState<{ field?: "code" | "name"; text: string }>();
  const problem = useId();
  const directory = useDirectory(locale);

  const brandsState = useAdminData<Brand[]>(`/admin/brands?v=${version}`);
  const tagsState = useAdminData<Tag[]>(`/admin/tags?v=${version}`);

  async function mutateAndReload(work: () => Promise<string | null>) {
    if (busy) return;
    setBusy(true);
    try {
      await work();
      setVersion((v) => v + 1);
    } finally {
      setBusy(false);
    }
  }

  const wrong = (field: "code" | "name") => createError?.field === field ? { "aria-invalid": true, "aria-describedby": problem } : {};
  /** The wrong field gets the focus once its message is there, so the message is read out with it. */
  function refuse(form: HTMLFormElement, text: string, field?: "code" | "name") {
    flushSync(() => { setBusy(false); setCreateError({ field, text }); });
    form.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus();
  }

  async function createBrand(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const fields = new FormData(form);
    const code = String(fields.get("code") ?? "").trim().toLowerCase();
    const name = String(fields.get("name") ?? "").trim();
    setCreateError(undefined);
    if (!code || !name) {
      refuse(form, vi ? "Vui lòng nhập mã và tên thương hiệu." : "Please enter a brand code and name.");
      return;
    }
    setBusy(true);
    try {
      const created = await request<Brand>("/admin/brands", {
        method: "POST",
        body: JSON.stringify({ code, name }),
      });
      directory.openWith(created.code, () => {
        if (brandsState.data) brandsState.setData(sortBrands([...brandsState.data, created]));
        setSearch("");
        setFilter("all");
      });
      saved(vi ? "Đã thêm thương hiệu." : "Brand added.");
    } catch (failure) {
      if (failure instanceof RequestError && failure.code === "brand_exists") {
        refuse(form, vi ? "Mã thương hiệu đã tồn tại." : "Brand code already exists.", "code");
      } else if (failure instanceof RequestError && failure.code === "brand_name_exists") {
        refuse(form, vi ? "Tên thương hiệu đã tồn tại." : "Brand name already exists.", "name");
      } else {
        refuse(form, vi ? "Không thể thêm thương hiệu." : "Could not add the brand.");
      }
    } finally {
      setBusy(false);
    }
  }

  async function createTag(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const fields = new FormData(form);
    const code = String(fields.get("code") ?? "").trim().toLowerCase();
    const name_vi = String(fields.get("name_vi") ?? "").trim();
    const name_en = String(fields.get("name_en") ?? "").trim();
    setCreateError(undefined);
    if (!code || !name_vi || !name_en) {
      refuse(form, vi ? "Vui lòng nhập mã và tên song ngữ." : "Please enter a code and both localized names.");
      return;
    }
    setBusy(true);
    try {
      const created = await request<Tag>("/admin/tags", {
        method: "POST",
        body: JSON.stringify({ code, name_vi, name_en }),
      });
      directory.openWith(created.code, () => {
        if (tagsState.data) tagsState.setData(sortTags([...tagsState.data, created]));
        setSearch("");
        setFilter("all");
      });
      saved(vi ? "Đã thêm nhãn." : "Tag added.");
    } catch (failure) {
      if (failure instanceof RequestError && failure.code === "tag_exists") {
        refuse(form, vi ? "Mã nhãn đã tồn tại." : "Tag code already exists.", "code");
      } else {
        refuse(form, vi ? "Không thể thêm nhãn." : "Could not add the tag.");
      }
    } finally {
      setBusy(false);
    }
  }

  const shown = <Row extends Brand | Tag>(rows: Row[] | undefined, names: (row: Row) => string[]) => (rows ?? []).filter((row) =>
    (filter === "all" || row.retired === (filter === "retired")) && matches(search, row.code, ...names(row)));
  const brands = tab === "brands";
  const state = brands ? brandsState : tagsState;
  const addName = brands ? (vi ? "Thêm thương hiệu" : "Add brand") : (vi ? "Thêm nhãn" : "Add tag");
  const noun = brands ? (vi ? "thương hiệu" : "brands") : (vi ? "nhãn" : "tags");
  const clear = <Button variant="outline" onClick={() => { setSearch(""); setFilter("all"); }}>{vi ? "Xóa bộ lọc" : "Clear filters"}</Button>;
  const empty = state.data?.length
    ? <Nothing next={clear}>{vi ? `Không có ${noun} phù hợp.` : `No matching ${noun}.`}</Nothing>
    : <Nothing next={vi ? `Chọn “${addName}” để bắt đầu.` : `Choose “${addName}” to start.`}>{vi ? `Chưa có ${noun}.` : `No ${noun} yet.`}</Nothing>;
  const createActions = <>
    {createError && <p id={problem} role="alert" className="notice">{createError.text}</p>}
    <div className="directory-actions">
      <WaitButton type="submit" busy={busy}>{addName}</WaitButton>
      <Button type="button" variant="ghost" onClick={() => { setCreateError(undefined); directory.close(); }}>{vi ? "Hủy" : "Cancel"}</Button>
    </div>
  </>;
  const card = { vi, busy, onMutate: mutateAndReload, onClose: directory.close, onRemoved: directory.removed };
  const [stateHead, codeHead, countHead] = vi ? ["Trạng thái", "Mã", "Sản phẩm"] : ["Status", "Code", "Products"];

  return (
    <div className="directory-page">
      <PageHeader title={vi ? "Thương hiệu & nhãn" : "Brands & tags"} action={state.data && <AddButton directory={directory}>{addName}</AddButton>} />
      <ViewTabs label={vi ? "Phân loại quản trị" : "Catalogue classification"} value={tab}
        views={[["brands", vi ? "Thương hiệu" : "Brands"], ["tags", vi ? "Nhãn sản phẩm" : "Product tags"]]}
        choose={(next) => directory.leave(() => { setTab(next); setCreateError(undefined); directory.setOpen(null); })}>
        <p className="directory-note">{brands
          ? (vi ? "Khách thấy thương hiệu trên trang sản phẩm và trong bộ lọc." : "Customers see brands on product pages and in the filters.")
          : (vi ? "Nhãn chỉ dùng trong trang quản lý, khách không thấy." : "Tags are for the staff pages only; customers do not see them.")}</p>
        {state.error ? <ErrorState title={vi ? `Không tải được danh sách ${noun}.` : `Could not load ${noun}.`}
          action={<Button loading={state.refreshing} onClick={() => setVersion((current) => current + 1)}>{vi ? "Thử lại" : "Retry"}</Button>} />
          : !state.data ? <Loading locale={locale} rows={6} />
          : <>
            {state.data.length > 0 && <div className="directory-filter">
              <label>
                {vi ? "Tìm kiếm" : "Search"}
                <Input type="search" value={search} maxLength={180} placeholder={vi ? "Mã hoặc tên" : "Code or name"} onChange={(e) => setSearch(e.target.value)} />
              </label>
              <label>
                {vi ? "Trạng thái" : "Status"}
                <NativeSelect value={filter} onChange={(e) => setFilter(e.target.value as StatusFilter)}>
                  <option value="all">{vi ? "Tất cả" : "All"}</option>
                  <option value="active">{vi ? "Đang dùng" : "Active"}</option>
                  <option value="retired">{vi ? "Đã ngừng dùng" : "Retired"}</option>
                </NativeSelect>
              </label>
            </div>}
            {brands ? (
              <Directory directory={directory} rows={shown(brandsState.data, (row) => [row.name])} empty={empty}
                heads={[vi ? "Tên thương hiệu" : "Brand name", codeHead, countHead, stateHead]}
                cells={(row) => <>
                  <span>{row.name}</span><span>{row.code}</span><span>{products(row.product_count, vi)}</span><StateBadge retired={row.retired} vi={vi} />
                </>}
                editor={(row) => <BrandCard row={row} {...card} />}
                create={<form className="admin-panel" onSubmit={(e) => void createBrand(e)}>
                  <h2>{addName}</h2>
                  <fieldset disabled={busy}>
                    <label>
                      {vi ? "Mã thương hiệu (ví dụ: specialized)" : "Brand code (e.g. specialized)"}
                      <Input name="code" autoFocus {...wrong("code")} required maxLength={80} pattern={CODE_PATTERN} />
                    </label>
                    <label>
                      {vi ? "Tên thương hiệu" : "Brand name"}
                      <Input name="name" {...wrong("name")} required maxLength={180} />
                    </label>
                    {createActions}
                  </fieldset>
                </form>} />
            ) : (
              <Directory directory={directory} rows={shown(tagsState.data, (row) => [row.name_vi, row.name_en])} empty={empty}
                heads={[...(vi ? ["Tên tiếng Việt", "Tên tiếng Anh"] : ["English name", "Vietnamese name"]), codeHead, countHead, stateHead]}
                cells={(row) => <>
                  <span>{vi ? row.name_vi : row.name_en}</span><span lang={vi ? "en" : "vi"}>{vi ? row.name_en : row.name_vi}</span>
                  <span>{row.code}</span><span>{products(row.product_count, vi)}</span><StateBadge retired={row.retired} vi={vi} />
                </>}
                editor={(row) => <TagCard row={row} {...card} />}
                create={<form className="admin-panel" onSubmit={(e) => void createTag(e)}>
                  <h2>{addName}</h2>
                  <fieldset disabled={busy}>
                    <label>
                      {vi ? "Mã nhãn (ví dụ: moi-ve)" : "Tag code (e.g. new-arrival)"}
                      <Input name="code" autoFocus {...wrong("code")} required maxLength={80} pattern={CODE_PATTERN} />
                    </label>
                    <label>
                      {vi ? "Tên tiếng Việt" : "Vietnamese name"}
                      <Input name="name_vi" required maxLength={180} />
                    </label>
                    <label>
                      {vi ? "Tên tiếng Anh" : "English name"}
                      <Input name="name_en" required maxLength={180} />
                    </label>
                    {createActions}
                  </fieldset>
                </form>} />
            )}
          </>}
      </ViewTabs>
    </div>
  );
}
