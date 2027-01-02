import { useEffect, useState } from "react";
import { useNavigate } from "react-router";
import { address, type Item } from "./admin-nav";
import { orderCode, type Locale } from "./api";
import { Command, CommandDialog, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList } from "./components/ui/command";
import { useAdminData } from "./staff-request";

type Props = { pages: Item[]; locale: Locale; label: string; toggle: (next: boolean) => void };

const fold = (word: string) => word.toLowerCase().normalize("NFD").replace(/\p{M}/gu, "").replaceAll("đ", "d");

/** Mounted only while the window is open, so each opening starts with an empty field. */
function Palette({ pages, locale, label, toggle }: Props) {
  const vi = locale === "vi";
  const [value, setValue] = useState("");
  const [term, setTerm] = useState("");
  const navigate = useNavigate();
  useEffect(() => {
    const timer = setTimeout(() => setTerm(value.trim()), 250);
    return () => clearTimeout(timer);
  }, [value]);
  const query = term && term === value.trim() ? new URLSearchParams({ q: term, limit: "6" }) : null;
  const orders = useAdminData<{ id: string; customer_name?: string; demo?: boolean }[]>(query ? "/admin/orders?" + query : null);
  function go(path: string) {
    toggle(false);
    navigate(address(path));
  }
  return <Command label={label} shouldFilter={false} className="desk-palette">
    <CommandInput data-autofocus="" aria-label={label} placeholder={label} value={value} maxLength={320} onValueChange={setValue} />
    <CommandList>
      <CommandEmpty>{orders.error ? (vi ? "Không tải được đơn hàng." : "Could not load orders.") : value.trim() && !orders.data ? (vi ? "Đang tìm…" : "Searching…") : (vi ? "Không có kết quả." : "No results.")}</CommandEmpty>
      <CommandGroup heading={vi ? "Trang" : "Pages"}>
        {pages.filter(item => fold(item.slice(0, 3).join(" ")).includes(fold(value.trim()))).map(([path, vn, en]) =>
          <CommandItem key={path} value={address(path)} onSelect={() => go(path)}>{vi ? vn : en}</CommandItem>)}
      </CommandGroup>
      {!!orders.data?.length && <CommandGroup heading={vi ? "Đơn hàng" : "Orders"}>
        {orders.data.map(row => <CommandItem key={row.id} value={row.id} onSelect={() => go("orders/" + encodeURIComponent(row.id))}>
          {orderCode(row.id)} {row.customer_name} {row.demo && (vi ? "Dữ liệu mẫu" : "Demo data")}
        </CommandItem>)}
      </CommandGroup>}
    </CommandList>
  </Command>;
}

/** The search window of the staff desk; its code loads when it is first opened. */
export function DeskPalette({ open, ...props }: Props & { open: boolean }) {
  return <CommandDialog open={open} onOpenChange={props.toggle} title={props.label} description={props.locale === "vi" ? "Dùng phím mũi tên để chọn." : "Use the arrow keys to select."}>
    <Palette {...props} />
  </CommandDialog>;
}
