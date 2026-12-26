import type { Locale } from "./api";
import { FieldDescription } from "./components/ui/field";

/** For staff inputs whose words may outlive the customer's account. The input points here with aria-describedby. */
export function NoNamesHint({ id, locale }: { id: string; locale: Locale }) {
  return <FieldDescription id={id}>
    {locale === "vi" ? "Đừng ghi tên hay số điện thoại của khách." : "Do not write the customer's name or phone number."}
  </FieldDescription>;
}
