import { useState } from "react";
import type { Locale } from "./api";
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle, AlertDialogTrigger } from "./components/ui/alert-dialog";
import { Button } from "./components/ui/button";

/** A button for what cannot be undone: it says what will happen and asks once more. */
export function ConfirmButton({ locale, label, title, text, keep, disabled, onConfirm }: { locale: Locale; label: string; title: string; text: string; keep?: string; disabled: boolean; onConfirm: () => void }) {
  const [open, setOpen] = useState(false);
  return <AlertDialog open={open} onOpenChange={setOpen}>
    <AlertDialogTrigger render={<Button type="button" variant="outline" disabled={disabled} />}>{label}</AlertDialogTrigger>
    <AlertDialogContent>
      <AlertDialogHeader>
        <AlertDialogTitle>{title}</AlertDialogTitle>
        <AlertDialogDescription>{text}</AlertDialogDescription>
      </AlertDialogHeader>
      <AlertDialogFooter>
        <AlertDialogCancel>{keep ?? (locale === "vi" ? "Hủy" : "Cancel")}</AlertDialogCancel>
        <AlertDialogAction type="button" onClick={() => { setOpen(false); onConfirm(); }}>{label}</AlertDialogAction>
      </AlertDialogFooter>
    </AlertDialogContent>
  </AlertDialog>;
}
