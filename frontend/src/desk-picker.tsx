import { useEffect, useRef, useState } from "react";
import type { Locale } from "./api";
import { Combobox, ComboboxContent, ComboboxEmpty, ComboboxInput, ComboboxItem, ComboboxList } from "./components/ui/combobox";
import { useAdminData } from "./staff-request";

export type DeskPickerProps<Item> = {
  label: string; placeholder: string; empty: string; path: string; code: (item: Item) => string; name: (item: Item) => string; value: string; onPick: (item: Item) => void; locale: Locale;
  /** How many matches the server sends at most. */
  limit?: number;
};

/** Searches on the server and fills in the fields below it, which still take a typed code. */
export function DeskPicker<Item>({ label, placeholder, empty, path, code, name, value, onPick, locale, limit }: DeskPickerProps<Item>) {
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
