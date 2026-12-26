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
  const area = useRef<HTMLDivElement>(null);
  const vi = locale === "vi";
  // Looking closer starts in the middle, where the product is.
  useEffect(() => {
    const box = area.current;
    if (closer && box) box.scrollTo((box.scrollWidth - box.clientWidth) / 2, (box.scrollHeight - box.clientHeight) / 2);
  }, [closer]);
  return <Dialog open={open} onOpenChange={(next) => { setCloser(false); onOpenChange(next); }}>
    <DialogContent className="photo-dialog" showCloseButton={false} finalFocus={button}>
      <DialogTitle>{alt}</DialogTitle>
      <div ref={area} className="photo-area" data-closer={closer || undefined} role="region" aria-label={vi ? "Ảnh phóng to" : "Enlarged photo"} tabIndex={closer ? 0 : undefined}>
        <img src={src} alt={alt} referrerPolicy="no-referrer" onClick={() => setCloser(!closer)} />
      </div>
      <div className="toolbar">
        <Button variant="outline" aria-pressed={closer} onClick={() => setCloser(!closer)}>{vi ? "Xem gần hơn" : "Look closer"}</Button>
        <DialogClose render={<Button variant="outline" />}>{vi ? "Đóng" : "Close"}</DialogClose>
      </div>
    </DialogContent>
  </Dialog>;
}
