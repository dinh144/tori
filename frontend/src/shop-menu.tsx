import { useRef, useSyncExternalStore } from "react";
import type { KeyboardEvent } from "react";
import { createPortal } from "react-dom";
import { Link, NavLink, useNavigate, useSearchParams } from "react-router";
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
const phoneSound = () => matchMedia("(max-width: 43.75em)");
function watchPhoneSound(update: () => void) {
  const query = phoneSound();
  query.addEventListener("change", update);
  return () => query.removeEventListener("change", update);
}

// The phone menu lists every entry; the wide header keeps the account beside the cart, voting in the footer and the chat in its corner.
export function ShopMenu({ locale }: { locale: Locale }) {
  return <nav aria-label={locale === "vi" ? "Danh mục cửa hàng" : "Shop navigation"}>
    {entries.filter(([path]) => !menuOnly.has(path)).map(([path, name]) => <NavLink key={path} to={`/${path}`}>{name[locale]}</NavLink>)}
  </nav>;
}

/** The entries over the whole phone screen. The browser's own popover opens, closes on Escape and gives the focus back. */
export function PhoneMenu({ locale, sound }: { locale: Locale; sound?: boolean }) {
  const showSound = useSyncExternalStore(watchPhoneSound, () => phoneSound().matches);
  const { listRef, handleKeyDown } = useListFocus<HTMLDivElement>({ itemSelector: '[role="menuitem"], [role="menuitemcheckbox"]' });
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
      onKeyDown={keys}>
      {/* Native autofocus runs as the popover opens, before any further keyboard input. */}
      {entries.map(([path, name], index) => <Link key={path} role="menuitem" to={`/${path}`} onClick={close}
        ref={index === 0 ? (link) => { link?.setAttribute("autofocus", ""); } : undefined}>{name[locale]}</Link>)}
      {showSound && <SoundToggle locale={locale} on={sound} menu />}
      <button type="button" role="menuitem" onClick={close}>{locale === "vi" ? "Đóng" : "Close"}</button>
    </div>, document.body)}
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
        aria-label={vi ? "Tên, hãng hoặc mã hàng (SKU)" : "Name, brand or SKU"} placeholder={vi ? "Tên, hãng hoặc mã hàng (SKU)" : "Name, brand or SKU"} />
      <Button type="submit">{vi ? "Tìm" : "Search"}</Button>
      <Button variant="outline" onClick={() => bar.current?.hidePopover()}>{vi ? "Đóng" : "Close"}</Button>
      <Link to="/scan" className="search-scan-link" onClick={() => bar.current?.hidePopover()}>{scanLabel}</Link>
    </form>, document.body)}
  </>;
}
