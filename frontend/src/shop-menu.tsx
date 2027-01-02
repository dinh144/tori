import { useLayoutEffect, useRef, useState } from "react";
import type { KeyboardEvent, ReactNode } from "react";
import { createPortal } from "react-dom";
import { Link, NavLink, useLocation, useNavigate, useSearchParams } from "react-router";
import { useListFocus } from "@astryxdesign/core/hooks";
import type { Locale } from "./api";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { SoundToggle } from "./sound-toggle";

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

// The pages whose filters and sort order a search takes along.
const lists = new Set(["/search", "/bikes", "/riding-gear", "/parts-tools"]);
const menuOnly = new Set<string>(["assistant", "launch", "account"]);
export function ShopMenu({ locale }: { locale: Locale }) {
  return <nav aria-label={locale === "vi" ? "Danh mục cửa hàng" : "Shop navigation"}>
    {entries.filter(([path]) => !menuOnly.has(path)).map(([path, name]) => <NavLink key={path} to={`/${path}`}>{name[locale]}</NavLink>)}
  </nav>;
}

/** The compact navigation and preferences below the shop bar. */
export function PhoneMenu({ locale, sound, preferences, notices }: {
  locale: Locale; sound?: boolean; preferences?: ReactNode; notices?: ReactNode;
}) {
  const { listRef, handleKeyDown } = useListFocus<HTMLDivElement>({ itemSelector: '[role="menuitem"], [role="menuitemcheckbox"]' });
  const trigger = useRef<HTMLButtonElement>(null);
  const first = useRef<HTMLAnchorElement>(null);
  const [open, setOpen] = useState(false);
  const label = locale === "vi" ? "Mở menu" : "Open menu";
  const close = (restore = true) => {
    setOpen(false);
    if (restore) trigger.current?.focus();
  };
  useLayoutEffect(() => {
    if (open) first.current?.focus();
  }, [open]);
  const { pathname } = useLocation();
  // Also for the logo and the Back button, which do not press anything in the menu.
  useLayoutEffect(() => {
    if (open) close(trigger.current?.parentElement?.contains(document.activeElement));
  }, [pathname]);
  const keys = (event: KeyboardEvent) => {
    if (event.key === "Escape") {
      event.preventDefault();
      close();
    } else if (!event.defaultPrevented && !(event.target as Element).closest("select, [role=switch]")) {
      handleKeyDown(event);
    }
  };
  return <div className="phone-menu">
    <button ref={trigger} id="phone-menu-trigger" type="button" onClick={() => open ? close() : setOpen(true)}
      aria-controls="phone-menu" aria-expanded={open} aria-haspopup="menu" aria-label={label}>
      <svg viewBox="0 0 24 24" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" aria-hidden="true"><path d="M3 8h18M3 16h18" /></svg>
    </button>
    <div hidden={!open} className="phone-menu-popup" onKeyDown={keys}>
      <div ref={listRef} id="phone-menu" role="menu" aria-label={label} onClick={(event) => {
        if ((event.target as Element).closest("[aria-controls=notices]")) close(false);
      }}>
        {entries.map(([path, name], index) => <NavLink key={path} role="menuitem" to={`/${path}`} onClick={() => close()}
          ref={index === 0 ? first : undefined}>{name[locale]}</NavLink>)}
        <SoundToggle locale={locale} on={sound} menu />
        {notices}
        <button type="button" role="menuitem" onClick={() => close()}>{locale === "vi" ? "Đóng" : "Close"}</button>
      </div>
      <div className="menu-preferences">{preferences}</div>
    </div>
  </div>;
}

/** The search field, laid over the header by the browser's own popover, so nothing below it moves. */
export function SearchBar({ locale, scanLabel }: { locale: Locale; scanLabel: string }) {
  const vi = locale === "vi";
  const bar = useRef<HTMLFormElement>(null);
  const field = useRef<HTMLInputElement>(null);
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const label = vi ? "Tìm sản phẩm" : "Find products";
  function search(typed: FormDataEntryValue | null) {
    const q = String(typed ?? "").trim();
    if (!q) return field.current?.focus();
    bar.current?.hidePopover();
    // The router's own parameters can be a render behind the filters.
    const next = new URLSearchParams(lists.has(window.location.pathname) ? window.location.search : "");
    // A bike type means nothing among all products, and a size only within a kind.
    next.delete("category");
    // Another list starts at its top again (src/product-list.tsx).
    next.delete("shown");
    if (!next.has("kind")) next.delete("size");
    next.set("q", q);
    void navigate(`/search?${next}`);
  }
  return <>
    <button type="button" popoverTarget="search-bar" aria-label={label}>
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" aria-hidden="true"><circle cx="10.5" cy="10.5" r="6.5" /><path d="m15.5 15.5 5 5" /></svg>
    </button>
    {createPortal(<form ref={bar} id="search-bar" popover="auto" role="search" aria-label={label} className="search-bar"
      // The words of the page that is open now, also after a removed filter or the back button.
      onBeforeToggle={(event) => { if (event.newState === "open" && field.current) field.current.value = params.get("q") ?? ""; }}
      onToggle={(event) => { if (event.newState === "open") field.current?.select(); }}
      onSubmit={(event) => { event.preventDefault(); search(new FormData(event.currentTarget).get("q")); }}>
      {/* The browser moves the focus to a field with this attribute as it opens the bar, so a phone shows its keyboard. */}
      <Input ref={(input: HTMLInputElement | null) => { field.current = input; input?.setAttribute("autofocus", ""); }} name="q" maxLength={80} autoComplete="off" enterKeyHint="search"
        aria-label={vi ? "Tên, hãng hoặc mã hàng (SKU)" : "Name, brand or SKU"} placeholder={vi ? "Tên, hãng, mã hàng" : "Name, brand, SKU"} />
      <Button type="submit">{vi ? "Tìm" : "Search"}</Button>
      <Button variant="outline" onClick={() => bar.current?.hidePopover()}>{vi ? "Đóng" : "Close"}</Button>
      <Link to="/scan" className="search-scan-link" onClick={() => bar.current?.hidePopover()}>{scanLabel}</Link>
    </form>, document.body)}
  </>;
}
