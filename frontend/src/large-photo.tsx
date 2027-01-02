import { useEffect, useRef, useState, type RefObject } from "react";
import type { Locale } from "./api";
import { Button } from "./components/ui/button";
import { Dialog, DialogClose, DialogContent, DialogTitle } from "./components/ui/photo-dialog";
import "./large-photo.css";

/** The photo on show over the whole window. The focus goes back to `button`, also when the photo itself opened it. */
export function LargePhoto({ src, alt, locale, open, onOpenChange, button }: {
  src: string; alt: string; locale: Locale; open: boolean; onOpenChange: (open: boolean) => void; button: RefObject<HTMLButtonElement | null>;
}) {
  const [closer, setCloser] = useState(false);
  const [loaded, setLoaded] = useState(false);
  const [failed, setFailed] = useState(false);
  const zoom = useRef<HTMLButtonElement>(null);
  const area = useRef<HTMLDivElement>(null);
  const vi = locale === "vi";
  // Looking closer starts in the middle, where the product is.
  useEffect(() => {
    const box = area.current;
    if (closer && box) box.scrollTo((box.scrollWidth - box.clientWidth) / 2, (box.scrollHeight - box.clientHeight) / 2);
  }, [closer]);
  return <Dialog open={open} onOpenChange={(next) => { setCloser(false); onOpenChange(next); }}>
    <DialogContent className="photo-dialog" showCloseButton={false} finalFocus={button} initialFocus={zoom}>
      <div className="photo-heading">
        <DialogTitle>{vi ? `Ảnh ${alt}` : `${alt} photo`}</DialogTitle>
        <DialogClose render={<Button variant="outline" />}>{vi ? "Đóng" : "Close"}</DialogClose>
      </div>
      <div ref={area} className="photo-area" data-closer={closer || undefined} role="region" aria-label={vi ? "Ảnh phóng to" : "Enlarged photo"} tabIndex={closer ? 0 : undefined} onKeyDown={(event) => {
        if (!closer || (event.key !== "ArrowLeft" && event.key !== "ArrowRight")) return;
        event.preventDefault();
        event.currentTarget.scrollBy({ left: event.key === "ArrowRight" ? 40 : -40, behavior: "instant" });
      }}>
        {!loaded && !failed && <p role="status">{vi ? "Đang tải ảnh…" : "Loading photo…"}</p>}
        {failed ? <p role="alert">{vi ? "Không tải được ảnh." : "Couldn’t load photo."}</p>
          : <img src={src} alt={alt} referrerPolicy="no-referrer" onLoad={() => setLoaded(true)} onError={() => { setFailed(true); setLoaded(false); setCloser(false); }} onClick={() => setCloser(!closer)} />}
      </div>
      <div className="photo-actions">
        {closer && <p>{vi ? "Kéo để xem chi tiết" : "Drag to inspect"}</p>}
        <Button ref={zoom} variant="outline" aria-pressed={closer} aria-disabled={!loaded && !failed || undefined}
          onClick={() => failed ? setFailed(false) : loaded && setCloser(!closer)}>
          {failed ? (vi ? "Thử lại" : "Retry") : closer ? (vi ? "Thu nhỏ" : "Zoom out") : (vi ? "Phóng to" : "Zoom in")}
        </Button>
      </div>
    </DialogContent>
  </Dialog>;
}
