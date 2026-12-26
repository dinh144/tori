import type { Locale } from "./api";
import { Input } from "./components/ui/input";
import { readPrice } from "./typed-numbers";

/** The amount in a price field of a form. */
export const priceIn = (form: FormData, name: string) => Number(readPrice(String(form.get(name))));

/** A required price of a staff form, typed as in the shop's price filter: "50.000", "50k", "1,5 triệu". */
export function PriceInput({ name, value, max, locale }: { name: string; value: number; max: number; locale: Locale }) {
  const check = (field: HTMLInputElement) => {
    const amount = Number(readPrice(field.value) || 0);
    field.setCustomValidity(!field.value || amount >= 1 && amount <= max ? "" : locale === "vi" ? "Hãy nhập giá bằng số, ví dụ 50.000 hoặc 50k." : "Enter the price as a number, for example 50,000 or 50k.");
  };
  return <Input name={name} inputMode="numeric" autoComplete="off" required maxLength={20} defaultValue={value.toLocaleString(locale === "vi" ? "vi-VN" : "en-US")} onChange={(event) => check(event.target)} />;
}
