import type { KeyboardEvent } from "react";
import { createPortal } from "react-dom";
import { Link, NavLink } from "react-router";
import { useListFocus } from "@astryxdesign/core/hooks";
import type { Locale } from "./api";

export const gearEntries = [
  ["riding-gear", { vi: "Đồ đi xe", en: "Riding gear" }],
  ["parts-tools", { vi: "Phụ tùng & dụng cụ", en: "Parts & tools" }],
] as const;

export const entries = [
  ["bikes", { vi: "Xe đạp", en: "Bikes" }],
  ...gearEntries,
  ["workshop", { vi: "Xưởng", en: "Workshop" }],
  ["stores", { vi: "Cửa hàng", en: "Stores" }],
  ["assistant", { vi: "Trợ lý AI", en: "AI assistant" }],
  ["launch", { vi: "Bình chọn", en: "Vote" }],
  ["account", { vi: "Tài khoản", en: "Account" }],
] as const;

const menuOnly = new Set<string>(["assistant", "launch", "account"]);

// The phone menu lists every entry; the wide header keeps the account beside the cart, voting in the footer and the chat in its corner.
export function ShopMenu({ locale }: { locale: Locale }) {
  return <nav aria-label={locale === "vi" ? "Danh mục cửa hàng" : "Shop navigation"}>
    {entries.filter(([path]) => !menuOnly.has(path)).map(([path, name]) => <NavLink key={path} to={`/${path}`}>{name[locale]}</NavLink>)}
  </nav>;
}

/** The entries over the whole phone screen. The browser's own popover opens, closes on Escape and gives the focus back. */
export function PhoneMenu({ locale }: { locale: Locale }) {
  const { listRef, handleKeyDown, focusFirst } = useListFocus<HTMLDivElement>();
  const label = locale === "vi" ? "Mở menu" : "Open menu";
  const close = () => listRef.current?.hidePopover();
  const keys = (event: KeyboardEvent) => {
    if (event.key === "Tab") close();
    else handleKeyDown(event);
  };
  return <div className="phone-menu">
    <button type="button" popoverTarget="phone-menu" aria-haspopup="menu" aria-label={label}>
      <svg viewBox="0 0 24 24" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" aria-hidden="true"><path d="M3 8h18M3 16h18" /></svg>
    </button>
    {createPortal(<div ref={listRef} id="phone-menu" popover="auto" role="menu" aria-label={label} className="phone-menu-popup"
      onKeyDown={keys} onToggle={(event) => { if (event.newState === "open") focusFirst(); }}>
      {entries.map(([path, name]) => <Link key={path} role="menuitem" to={`/${path}`} onClick={close}>{name[locale]}</Link>)}
      <button type="button" role="menuitem" onClick={close}>{locale === "vi" ? "Đóng" : "Close"}</button>
    </div>, document.body)}
  </div>;
}
