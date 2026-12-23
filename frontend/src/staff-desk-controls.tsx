import type { Locale } from "./api";
import { Button } from "./components/ui/button";
import { NativeSelect } from "./components/ui/native-select";
import { Loading } from "./states";

export type Store = { id: number; name_vi: string; name_en: string };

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
