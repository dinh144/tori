// Drop zone cut down from Dice UI file-upload (https://diceui.com), MIT; see THIRD_PARTY.md.
// Kept: drag and drop, paste, a zone and a button that open the picker, a hidden input. The caller owns the files.
import { useRef, useState, type ReactNode } from "react";
import { Button } from "./components/ui/button";

export function FileDrop({ accept, label, button, disabled, onFiles, children }: {
  accept: string; label: string; button: string; disabled: boolean; onFiles: (files: File[]) => void; children: ReactNode;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  const take = (files: Iterable<File>) => { if (!disabled) onFiles([...files]); };
  return <div data-dragging={over || undefined}
    className="my-2 flex cursor-pointer flex-col items-center gap-2 rounded-lg border-2 border-dashed border-(--border) p-4 text-center data-dragging:border-(--inverse) data-dragging:bg-(--stage)"
    onClick={(event) => { if (!disabled && !(event.target as Element).closest("button, input")) input.current?.click(); }}
    onDragOver={(event) => { event.preventDefault(); setOver(true); }}
    onDragLeave={(event) => { if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setOver(false); }}
    onDrop={(event) => { event.preventDefault(); setOver(false); take(event.dataTransfer.files); }}
    onPaste={(event) => { if (event.clipboardData.files.length) { event.preventDefault(); take(event.clipboardData.files); } }}>
    <p>{children}</p>
    <Button type="button" variant="outline" disabled={disabled} onClick={() => input.current?.click()}>{button}</Button>
    <input ref={input} type="file" hidden aria-label={label} accept={accept} multiple disabled={disabled}
      onChange={(event) => { take(event.target.files ?? []); event.target.value = ""; }} />
  </div>;
}
