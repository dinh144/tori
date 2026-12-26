import { useState } from "react";
import type { Locale } from "./api";
import { Button } from "./components/ui/button";

/** The share sheet of the device, or a copied link where there is none. */
export function ShareButton({ name, locale }: { name: string; locale: Locale }) {
  const vi = locale === "vi";
  const [copied, setCopied] = useState<boolean>();
  const sheet = "share" in navigator;

  async function share() {
    setCopied(undefined);
    // Only the product and its option: the rest of the address, such as an advert's click number, is the visitor's own.
    const { origin, pathname, search } = window.location;
    const sku = new URLSearchParams(search).get("sku");
    const url = origin + pathname + (sku ? `?${new URLSearchParams({ sku })}` : "");
    if (sheet) {
      try {
        return await navigator.share({ title: name, url });
      } catch (error) {
        // The visitor closed the sheet.
        if (error instanceof DOMException && error.name === "AbortError") return;
      }
    }
    try {
      await navigator.clipboard.writeText(url);
      setCopied(true);
    } catch {
      setCopied(false);
    }
  }

  return <div className="toolbar">
    <Button variant="outline" onClick={() => void share()}>{sheet ? (vi ? "Chia sẻ" : "Share") : (vi ? "Sao chép liên kết" : "Copy link")}</Button>
    {/* Not a second status beside the stock of the product. */}
    <span aria-live="polite">{copied === undefined ? "" : copied ? (vi ? "Đã sao chép liên kết." : "Link copied.") : (vi ? "Không sao chép được. Hãy chép địa chỉ trên thanh trình duyệt." : "Could not copy. Copy the address from the address bar of your browser.")}</span>
  </div>;
}
