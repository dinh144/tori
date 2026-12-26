import { useEffect, useState } from "react";
import type { Locale } from "./api";

/** Not in the DOM types: only Chromium browsers send it. */
type InstallOffer = Event & { prompt: () => Promise<unknown> };

/** Makes the desk pages an app of their own that opens the counter, and offers it when the browser can install it. */
export function DeskApp({ locale }: { locale: Locale }) {
  const [offer, setOffer] = useState<InstallOffer>();
  useEffect(() => {
    const keep = (event: Event) => { event.preventDefault(); setOffer(event as InstallOffer); };
    const installed = () => setOffer(undefined);
    window.addEventListener("beforeinstallprompt", keep);
    window.addEventListener("appinstalled", installed);
    void navigator.serviceWorker?.register("/counter-sw.js", { scope: "/admin" }).catch(() => { /* only the offline page is missing */ });
    // The shop itself is not an app: its own manifest comes back with its pages.
    const link = document.querySelector<HTMLLinkElement>("link[rel=manifest]");
    const shop = link?.getAttribute("href");
    link?.setAttribute("href", "/counter.webmanifest");
    return () => {
      window.removeEventListener("beforeinstallprompt", keep);
      window.removeEventListener("appinstalled", installed);
      if (shop) link?.setAttribute("href", shop);
    };
  }, []);
  // The browser takes one answer per offer, and sends a new one when it may be asked again.
  return offer && <button type="button" onClick={() => { setOffer(undefined); void offer.prompt(); }}>{locale === "vi" ? "Cài ứng dụng" : "Install app"}</button>;
}
