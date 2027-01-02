import { useState, type ReactNode } from "react";
import type { Locale } from "./api";
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle, AlertDialogTrigger } from "./components/ui/alert-dialog";
import { Button } from "./components/ui/button";

/** A button for what cannot be undone: it says what will happen and asks once more. `of` names the item of a list for a screen reader, `details` shows figures above the text. */
export function ConfirmButton({ locale, label, of, title, details, text, keep, variant = "outline", disabled, onConfirm }: { locale: Locale; label: string; of?: string; title: string; details?: ReactNode; text: ReactNode; keep?: string; variant?: "outline" | "ghost"; disabled: boolean; onConfirm: () => void }) {
  const [open, setOpen] = useState(false);
  return <AlertDialog open={open} onOpenChange={setOpen}>
    <AlertDialogTrigger render={<Button type="button" variant={variant} disabled={disabled} />}>{label}{of && <span className="sr-only"> {of}</span>}</AlertDialogTrigger>
    <AlertDialogContent>
      <AlertDialogHeader>
        <AlertDialogTitle>{title}</AlertDialogTitle>
        {details}
        <AlertDialogDescription>{text}</AlertDialogDescription>
      </AlertDialogHeader>
      <AlertDialogFooter>
        <AlertDialogCancel>{keep ?? (locale === "vi" ? "Hủy" : "Cancel")}</AlertDialogCancel>
        <AlertDialogAction type="button" onClick={() => { setOpen(false); onConfirm(); }}>{label}</AlertDialogAction>
      </AlertDialogFooter>
    </AlertDialogContent>
  </AlertDialog>;
}
