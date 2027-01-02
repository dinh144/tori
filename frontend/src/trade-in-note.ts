import type { Locale } from "./api";

// Apart from the trade-in page: the checkout needs only these words.
export type TradeIn = { id: string; store_id: number; bike: string; condition: string; status: "requested" | "quoted" | "declined"; credit_vnd: number | null; note: string | null;
  order_id: string | null; requested_at: string; expires_at?: string | null; revision: number; photo_ids: string[]; usable: boolean; received_order_id?: string | null; received_store_id?: number | null; resale_slug?: string | null; resale_code?: string | null; customer_email?: string; order_open?: boolean; proposed_vnd?: number | null; proposed_note?: string | null;
  photo_findings?: string[] };

export const language = (locale: Locale) => (english: string, vietnamese: string) => locale === "en" ? english : vietnamese;
// Staff check the old bike when the customer collects the new one, so the credit needs a pickup order.
export const collectNote = (locale: Locale, pickup?: boolean, received?: boolean) => received
  ? language(locale)("The credit is only for an order you collect at a store. The store already has the old bike.", "Khoản thu cũ chỉ dùng cho đơn nhận tại cửa hàng. Cửa hàng đã nhận xe cũ.")
  : pickup ? language(locale)("Bring the old bike when you come to collect the new one.", "Mang xe cũ khi đến nhận xe mới.")
  : language(locale)("The credit is only for an order you collect at a store. Bring the old bike.", "Khoản thu cũ chỉ dùng cho đơn nhận tại cửa hàng. Hãy mang theo xe cũ.");
/** `pickup`: the customer is placing an order to collect at a store. `received`: an earlier order brought the old bike. */
export const handoverNote = (locale: Locale, pickup?: boolean, received?: boolean) => {
  const text = language(locale);
  return `${collectNote(locale, pickup, received)} ` + text("The credit is for bikes on one order, never cash.", "Khoản thu cũ chỉ trừ vào giá xe trên một đơn hàng, không đổi ra tiền mặt.");
};
