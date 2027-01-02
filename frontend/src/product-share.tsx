import { useRef, useState } from "react";
import type { Locale } from "./api";
import { Button } from "./components/ui/button";

const copy = {
  vi: { share: "Chia sẻ", copied: "Đã sao chép liên kết.", failed: "Không thể sao chép liên kết." },
  en: { share: "Share", copied: "Link copied.", failed: "Couldn’t copy the link." },
};

export function ProductShare({ slug, gear, sku, locale }: { slug: string; gear: boolean; sku?: string; locale: Locale }) {
  const [status, setStatus] = useState<"copied" | "failed">();
  const sharing = useRef(false);
  const text = copy[locale];

  async function share() {
    if (sharing.current) return;
    sharing.current = true;
    setStatus(undefined);
    try {
      const url = new URL(window.location.origin);
      url.pathname = `/${gear ? "gear" : "bikes"}/${encodeURIComponent(slug)}`;
      if (!gear && sku) url.searchParams.set("sku", sku);
      const data = { url: url.href };
      if (navigator.share && (!navigator.canShare || navigator.canShare(data))) {
        try {
          await navigator.share(data);
          return;
        } catch (error) {
          if (error instanceof DOMException && error.name === "AbortError") return;
        }
      }
      await navigator.clipboard.writeText(data.url);
      setStatus("copied");
    } catch {
      setStatus("failed");
    } finally {
      sharing.current = false;
    }
  }

  return <div className="product-share">
    <Button type="button" variant="outline" onClick={() => void share()}>{text.share}</Button>
    <small role="status">{status && text[status]}</small>
  </div>;
}
