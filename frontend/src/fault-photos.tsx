import { useRef, useState } from "react";
import type { Locale } from "./api";

/** Small private photos, of a fault unless `label` names them otherwise; a press shows one over the whole window. */
export function FaultPhotos({ sources, locale, label }: { sources: string[]; locale: Locale; label?: (index: number) => string }) {
  const vi = locale === "vi";
  const [dialog, setDialog] = useState<typeof import("./large-photo")>();
  const [shown, setShown] = useState(0);
  const [open, setOpen] = useState(false);
  const [failed, setFailed] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  const name = label ?? ((index: number) => vi ? `Ảnh lỗi ${index + 1}` : `Fault photo ${index + 1}`);

  function enlarge(pressed: HTMLButtonElement, index: number) {
    button.current = pressed;
    setShown(index);
    setFailed(false);
    void import("./large-photo").then((found) => { setDialog(found); setOpen(true); }, () => setFailed(true));
  }

  return <>
    <span className="my-2 flex flex-wrap gap-2">{sources.map((source, index) => <button key={source} type="button" className="cursor-zoom-in overflow-hidden rounded-lg border border-(--line) p-0"
      aria-haspopup="dialog" aria-label={`${vi ? "Phóng to" : "Enlarge"}: ${name(index)}`} onClick={(event) => enlarge(event.currentTarget, index)}>
      <img className="block h-24 w-24 object-cover" src={source} alt="" loading="lazy" />
    </button>)}</span>
    {failed && <p role="alert">{vi ? "Không mở được ảnh lớn. Hãy thử lại." : "The large photo could not open. Try again."}</p>}
    {dialog && <dialog.LargePhoto src={sources[shown]} alt={name(shown)} locale={locale} open={open} onOpenChange={setOpen} button={button} />}
  </>;
}
