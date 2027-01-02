import { useState } from "react";
import type { Locale } from "./api";
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle, AlertDialogTrigger } from "./components/ui/alert-dialog";
import { Button } from "./components/ui/button";

/** A button for what cannot be undone: it says what will happen and asks once more. `of` names the item of a list for a screen reader. */
export function ConfirmButton({ locale, label, of, title, text, keep, disabled, onConfirm, confirmation }: {
  locale: Locale; label: string; of?: string; title: string; text: string; keep?: string; disabled: boolean; onConfirm: () => void;
  confirmation?: { label: string; className: string; variant: "destructive" };
}) {
  const [open, setOpen] = useState(false);
  return <AlertDialog open={open} onOpenChange={setOpen}>
    <AlertDialogTrigger render={<Button type="button" variant="outline" disabled={disabled} />}>{label}{of && <span className="sr-only"> {of}</span>}</AlertDialogTrigger>
    <AlertDialogContent className={confirmation?.className}>
      <AlertDialogHeader>
        <AlertDialogTitle>{title}</AlertDialogTitle>
        <AlertDialogDescription>{text}</AlertDialogDescription>
      </AlertDialogHeader>
      <AlertDialogFooter>
        <AlertDialogCancel>{keep ?? (locale === "vi" ? "Hủy" : "Cancel")}</AlertDialogCancel>
        <AlertDialogAction type="button" variant={confirmation?.variant ?? "outline"} onClick={() => { setOpen(false); onConfirm(); }}>{confirmation?.label ?? label}</AlertDialogAction>
      </AlertDialogFooter>
    </AlertDialogContent>
  </AlertDialog>;
}
