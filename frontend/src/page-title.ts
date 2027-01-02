import { useEffect } from "react";
import type { Locale } from "./api";
import { policyLinks } from "./policy-links";
import { entries } from "./shop-menu";

const names: Record<string, Record<Locale, string>> = {
  ...Object.fromEntries(entries),
  ...Object.fromEntries(policyLinks),
  admin: { vi: "Quản trị", en: "Admin" },
  assistant: { vi: "Hỏi Tori", en: "Ask Tori" },
  bench: { vi: "Ráp thử", en: "Ride Bench" },
  cart: { vi: "Giỏ hàng", en: "Cart" },
  checkout: { vi: "Thanh toán", en: "Checkout" },
  compare: { vi: "So sánh xe đạp", en: "Compare bikes" },
  faq: { vi: "Câu hỏi thường gặp", en: "Frequently asked questions" },
  fit: { vi: "Tìm cỡ xe", en: "Find my fit" },
  gear: { vi: "Sản phẩm", en: "Product" },
  journal: { vi: "Nhật ký", en: "Journal" },
  me: { vi: "Xe của tôi", en: "My bikes" },
  orders: { vi: "Đơn hàng", en: "Order" },
  "pre-owned": { vi: "Xe cũ đã kiểm tra", en: "Inspected pre-owned bikes" },
  rides: { vi: "Đạp chung", en: "Group rides" },
  routes: { vi: "Cung đường đạp thử", en: "Sample rides" },
  search: { vi: "Tìm sản phẩm", en: "Find products" },
  support: { vi: "Hỗ trợ", en: "Support" },
  "": { vi: "Cửa hàng xe đạp", en: "Bike shop" },
  "test-ride": { vi: "Đặt lịch thử xe", en: "Book a test ride" },
};

const tradeIn = { vi: "Thu cũ đổi mới", en: "Trade in your bike" };

export const shopDescription = {
  vi: "Tori là cửa hàng xe đạp, đồ đi xe, phụ tùng và dịch vụ xưởng. Đây là đồ án môn học.",
  en: "Tori is a bike shop with riding gear, parts and workshop services. It is a student project.",
};

/** The name of the page an address opens. */
export const pathTitle = (pathname: string, locale: Locale) =>
  pathname === "/trade-in" || pathname === "/account/trade-in" ? tradeIn[locale] : names[pathname.split("/")[1]]?.[locale];
export const tabTitle = (name?: string) => name ? `${name} | Tori` : "Tori";

/** Names the tab after what a page has loaded, over the title of its address. */
export function usePageTitle(name?: string) {
  useEffect(() => { if (name) document.title = tabTitle(name); }, [name]);
}
