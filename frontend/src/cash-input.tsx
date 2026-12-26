import { useState } from "react";
import type { Locale } from "./api";
import { Input } from "./components/ui/input";
import { Label } from "./components/ui/label";
import { cashDigits, cashText, groupDigits } from "./counter-cart";

/** An amount in dong; it shows how the digits read, for 500000 and 5000000 look alike. */
export function CashInput({ locale, label, value, setValue, name }: { locale: Locale; label: string; value: string; setValue: (value: string) => void; name: string }) {
  const digits = cashDigits(value);
  const [wrong, setWrong] = useState(false);
  const unread = wrong && !!value && !digits;
  return <><Label>{label}<Input name={name} inputMode="numeric" autoComplete="off" required maxLength={16} value={value} aria-invalid={unread || undefined} aria-describedby={unread ? `${name}-unread` : undefined}
    onChange={(event) => { setWrong(false); setValue(cashText(event.target.value, value, locale)); }}
    onBlur={() => { setWrong(!digits); if (digits) setValue(groupDigits(digits, locale)); }} /></Label>
    {unread && <span id={`${name}-unread`} role="alert">{locale === "vi" ? "Hãy nhập số tiền bằng số, ví dụ 500.000 hoặc 500k." : "Enter the amount as a number, for example 500,000 or 500k."}</span>}</>;
}
