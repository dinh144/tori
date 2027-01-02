import { useLayoutEffect, useState, useSyncExternalStore } from "react";
import type { Locale } from "./api";

/** Not in the DOM types: only Chromium browsers send it. */
type InstallOffer = Event & { prompt: () => Promise<unknown> };

const hidden = "tori-install-hidden";
let offer: { desk: boolean; event: InstallOffer } | undefined;
const listeners = new Set<() => void>();
const keep = (next?: typeof offer) => { offer = next; listeners.forEach((listener) => listener()); };

// Listened for from the start: the browser may offer before the footer is drawn, and offers only once.
globalThis.addEventListener?.("beforeinstallprompt", (event) => {
  event.preventDefault();
  keep({ desk: /^\/admin(?:\/|$)/i.test(location.pathname), event: event as InstallOffer });
});
globalThis.addEventListener?.("appinstalled", () => keep());

const subscribe = (listener: () => void) => { listeners.add(listener); return () => { listeners.delete(listener); }; };

export function useAppInstallScope(desk: boolean) {
  useLayoutEffect(() => {
    const manifest = desk ? "/counter.webmanifest" : "/manifest.webmanifest";
    const link = document.querySelector('link[rel="manifest"]');
    if (link?.getAttribute("href") !== manifest) link?.setAttribute("href", manifest);
    void (desk ? navigator.serviceWorker?.register("/counter-sw.js", { scope: "/admin" })
      : navigator.serviceWorker?.register("/shop-sw.js"))?.catch(() => { /* only the offline page is missing */ });
  }, [desk]);
}

export function useInstallOffer(desk: boolean) {
  return useSyncExternalStore(subscribe, () => offer?.desk === desk ? offer.event : undefined);
}

export function promptInstall(event: InstallOffer) {
  keep();
  void event.prompt();
}

/** A quiet line in the footer: a button where the browser can install the shop, a hint on an iPhone or iPad, which cannot be asked. */
export function InstallApp({ locale }: { locale: Locale }) {
  const current = useInstallOffer(false);
  const [closed, setClosed] = useState(() => localStorage.getItem(hidden) !== null);
  // An iPad calls itself a Mac, but no Mac has a touch screen.
  const apple = /iPhone|iPod|iPad/.test(navigator.userAgent) || navigator.userAgent.includes("Macintosh") && navigator.maxTouchPoints > 1;
  const installed = matchMedia("(display-mode: standalone)").matches || (navigator as { standalone?: boolean }).standalone;
  if (closed || installed || !(current || apple)) return null;
  const vi = locale === "vi";
  // The line leaves the page with its button, so the keyboard goes back to the top of the footer.
  const leave = (button: HTMLElement) => button.closest("footer")?.querySelector("a")?.focus();
  return <div className="install-app">
    {current
      ? <button type="button" onClick={(event) => { leave(event.currentTarget); promptInstall(current); }}>{vi ? "Cài ứng dụng" : "Install app"}</button>
      : <p>{vi ? "Cài trên iPhone, iPad: trong Safari, bấm Chia sẻ rồi chọn “Thêm vào MH chính”." : "Install on iPhone or iPad: in Safari, tap Share, then “Add to Home Screen”."}</p>}
    <button type="button" aria-label={vi ? "Ẩn lời mời cài" : "Hide install offer"} onClick={(event) => { leave(event.currentTarget); localStorage.setItem(hidden, ""); setClosed(true); }}>{vi ? "Ẩn" : "Hide"}</button>
  </div>;
}
