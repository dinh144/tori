import { useEffect, useRef, useState } from "react";
import type { Locale } from "./api";
import { Button } from "./components/ui/button";
import { Combobox, ComboboxContent, ComboboxEmpty, ComboboxInput, ComboboxItem, ComboboxList } from "./components/ui/combobox";
import { NativeSelect } from "./components/ui/native-select";
import { useAdminData } from "./staff-request";
import { Loading } from "./states";

export type Store = { id: number; name_vi: string; name_en: string };

/** What the shop sells, in both languages. */
export const kinds = {
  bike: ["Xe đạp", "Bikes"], accessory: ["Phụ kiện", "Accessories"],
  helmet: ["Mũ bảo hiểm", "Helmets"], part: ["Phụ tùng", "Parts"],
  tool: ["Dụng cụ", "Tools"], wear: ["Trang phục", "Clothing"],
  electronics: ["Thiết bị điện tử", "Electronics"],
};

export function LoadStatus({ locale, error }: { locale: Locale; error?: boolean }) {
  return error ? <p role="alert">{locale === "vi" ? "Không thể tải dữ liệu." : "Could not load data."}</p>
    : <Loading locale={locale} />;
}

export function StoreSelect({ stores, value, setValue, locale }: { stores: Store[]; value: number; setValue: (value: number) => void; locale: Locale }) {
  return <label>{locale === "vi" ? "Cửa hàng" : "Store"}<NativeSelect value={value} onChange={(event) => setValue(Number(event.target.value))}>
    {stores.map((row) => <option key={row.id} value={row.id}>{locale === "vi" ? row.name_vi : row.name_en}</option>)}
  </NativeSelect></label>;
}

export function PageButtons({ locale, offset, go, size, more }: { locale: Locale; offset: number; go: (offset: number) => void; size: number; more: boolean }) {
  return <div className="staff-actions"><Button disabled={!offset} onClick={() => go(offset - size)}>{locale === "vi" ? "Trang trước" : "Previous page"}</Button><Button disabled={!more} onClick={() => go(offset + size)}>{locale === "vi" ? "Trang sau" : "Next page"}</Button></div>;
}

/** Searches on the server and fills in the fields below it, which still take a typed code. */
export function DeskPicker<Item>({ label, placeholder, empty, path, code, name, value, onPick, locale, limit }: {
  label: string; placeholder: string; empty: string; path: string; code: (item: Item) => string; name: (item: Item) => string; value: string; onPick: (item: Item) => void; locale: Locale;
  /** How many matches the server sends at most. */
  limit?: number;
}) {
  const vi = locale === "vi";
  const [term, setTerm] = useState("");
  const [asked, setAsked] = useState("");
  const [open, setOpen] = useState(false);
  const [picked, setPicked] = useState<Item>();
  const root = useRef<HTMLDivElement>(null);
  // At the bottom of a phone the list has no room.
  useEffect(() => { if (open) root.current?.scrollIntoView({ block: "center" }); }, [open]);
  useEffect(() => {
    const timer = window.setTimeout(() => setAsked(term.trim()), 250);
    return () => clearTimeout(timer);
  }, [term]);
  const { data, error } = useAdminData<Item[]>(open ? `${path}q=${encodeURIComponent(asked)}` : null);
  return <div ref={root} className="desk-picker grid gap-1">
    <label>{label}<Combobox items={data ?? []} filter={null} open={open} onOpenChange={setOpen} itemToStringLabel={name} value={null as Item | null} inputValue={term} onInputValueChange={(typed, { reason }) => setTerm(reason === "item-press" ? "" : typed)}
      onValueChange={(item) => { if (item) { setPicked(item); onPick(item); } }}>
      <ComboboxInput placeholder={placeholder} />
      <ComboboxContent>
        <ComboboxEmpty>{error ? vi ? "Không thể tải dữ liệu. Hãy nhập mã bên dưới." : "Could not load data. Type the code below." : data ? empty : vi ? "Đang tìm…" : "Searching…"}</ComboboxEmpty>
        <ComboboxList>{(item: Item) => <ComboboxItem key={code(item)} value={item} className="min-h-11 text-base">{name(item)}</ComboboxItem>}</ComboboxList>
        {data && data.length === limit && <p role="status" className="px-3 py-2">{vi ? `Chỉ hiện ${limit} kết quả đầu. Gõ thêm để thu hẹp.` : `Only the first ${limit} are shown. Type more to narrow.`}</p>}
      </ComboboxContent>
    </Combobox></label>
    <p role="status">{picked && code(picked) === value && <>{vi ? "Đã chọn" : "Chosen"}: {name(picked)}</>}</p>
  </div>;
}
