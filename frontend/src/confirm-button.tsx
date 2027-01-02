import { useState, type ReactNode } from "react";
import { flushSync } from "react-dom";
import type { Locale } from "./api";
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle, AlertDialogTrigger } from "./components/ui/alert-dialog";
import { Button } from "./components/ui/button";

/** A button for what cannot be undone: it says what will happen and asks once more. `of` names the item of a list for a screen reader, `details` shows figures above the text. */
// Here and below the window closes before the answer is acted on: closing gives the focus back, and the action may then move it.
export function ConfirmButton({ locale, label, of, title, details, text, keep, variant = "outline", disabled, onConfirm, confirmation }: {
  locale: Locale; label: string; of?: string; title: string; details?: ReactNode; text: ReactNode; keep?: string; variant?: "outline" | "ghost"; disabled: boolean; onConfirm: () => void;
  confirmation?: { label: string; className: string; variant: "destructive" };
}) {
  const [open, setOpen] = useState(false);
  return <AlertDialog open={open} onOpenChange={setOpen}>
    <AlertDialogTrigger render={<Button type="button" variant={variant} disabled={disabled} />}>{label}{of && <span className="sr-only"> {of}</span>}</AlertDialogTrigger>
    <AlertDialogContent className={confirmation?.className}>
      <AlertDialogHeader>
        <AlertDialogTitle>{title}</AlertDialogTitle>
        {details}
        <AlertDialogDescription>{text}</AlertDialogDescription>
      </AlertDialogHeader>
      <AlertDialogFooter>
        <AlertDialogCancel>{keep ?? (locale === "vi" ? "Hủy" : "Cancel")}</AlertDialogCancel>
        <AlertDialogAction type="button" variant={confirmation?.variant ?? "outline"} onClick={() => { flushSync(() => setOpen(false)); onConfirm(); }}>{confirmation?.label ?? label}</AlertDialogAction>
      </AlertDialogFooter>
    </AlertDialogContent>
  </AlertDialog>;
}

/** Asks once before another row takes away what was typed: `leave` goes on at once, or after the answer when something is unsaved. Put `question` on the page. */
export function useLeaveQuestion(locale: Locale) {
  const vi = locale === "vi";
  const [next, setNext] = useState<() => void>();
  return {
    leave(unsaved: boolean, go: () => void) {
      if (unsaved) setNext(() => go);
      else go();
    },
    question: <AlertDialog open={!!next} onOpenChange={(open) => { if (!open) setNext(undefined); }}>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>{vi ? "Bỏ nội dung chưa lưu?" : "Discard what is not saved?"}</AlertDialogTitle>
          <AlertDialogDescription>{vi ? "Nội dung bạn đang nhập sẽ mất khi chuyển sang mục khác." : "What you typed is lost when you go to another item."}</AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>{vi ? "Viết tiếp" : "Keep editing"}</AlertDialogCancel>
          <AlertDialogAction type="button" variant="outline" onClick={() => { flushSync(() => setNext(undefined)); next?.(); }}>{vi ? "Bỏ nội dung" : "Discard"}</AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>,
  };
}
