import { useLayoutEffect, useRef, useState, type PointerEvent } from "react";
import type { Locale } from "./api";
import { Button } from "./components/ui/button";
import { Label } from "./components/ui/label";
import { Textarea } from "./components/ui/textarea";
import { journalParagraphs, moveJournalParagraph } from "./journal-blocks";

type BodyProps = {
  language: Locale;
  value: string;
  limit: number;
  readOnly: boolean;
  onChange: (value: string) => void;
};

export function AdminJournalBody({ language, value, limit, readOnly, onChange }: BodyProps) {
  const vi = language === "vi";
  const id = `journal-${language}-body`;
  const title = vi ? "Nội dung" : "Body";
  const [editing, setEditing] = useState(!value.trim());
  const [lastMove, setLastMove] = useState<{ index: number; step?: number; message: string; channel: number }>();
  const [target, setTarget] = useState<number>();
  const drag = useRef<{ pointer: number; from: number } | null>(null);
  const list = useRef<HTMLOListElement>(null);
  const paragraphs = journalParagraphs(value);

  useLayoutEffect(() => {
    if (!lastMove) return;
    const { index, step } = lastMove;
    const block = list.current?.querySelector<HTMLLIElement>(`[data-journal-block="${index}"]`);
    (block?.querySelector<HTMLButtonElement>(`button[data-step="${step}"]:enabled:not([aria-disabled="true"])`) ?? block)?.focus();
  }, [lastMove]);

  function move(from: number, to: number, step?: number) {
    if (readOnly || from === to || to < 0 || to >= paragraphs.length) return;
    const next = moveJournalParagraph(value, from, to);
    if (next !== value) onChange(next);
    const message = vi
      ? `Đã chuyển đoạn ${from + 1} đến vị trí ${to + 1} trên ${paragraphs.length}.`
      : `Moved paragraph ${from + 1} to position ${to + 1} of ${paragraphs.length}.`;
    setLastMove((previous) => ({ index: to, step, message, channel: previous?.channel === 0 ? 1 : 0 }));
  }

  function dropIndex(event: PointerEvent) {
    const block = document.elementFromPoint(event.clientX, event.clientY)?.closest("[data-journal-block]");
    return block && block.parentElement === list.current ? Number(block.getAttribute("data-journal-block")) : undefined;
  }

  function resetDrag(pointer: number) {
    if (drag.current?.pointer !== pointer) return;
    drag.current = null;
    setTarget(undefined);
  }

  return <div className="mb-3">
    <div className="mb-1 flex flex-wrap items-center justify-between gap-2">
      {editing ? <Label htmlFor={id}>{title}</Label> : <span id={`${id}-label`}>{title}</span>}
      {!readOnly && <Button type="button" size="sm" variant="outline" onClick={() => setEditing(!editing)}>
        {editing ? (vi ? "Xem các đoạn" : "View paragraphs") : (vi ? "Sửa văn bản" : "Edit text")}
      </Button>}
    </div>
    {editing ? <Textarea id={id} rows={6} maxLength={limit} readOnly={readOnly} value={value} onChange={(event) => onChange(event.target.value)} />
      : paragraphs.length === 0 ? <p className="text-sm text-muted-foreground">{vi ? "Chưa có nội dung." : "No body text yet."}</p>
      : <ol ref={list} role="list" aria-labelledby={`${id}-label`} className="space-y-2">
        {paragraphs.map((paragraph, index) => <li key={index} tabIndex={-1} data-journal-block={index}
          className={`min-w-0 space-y-2 rounded-lg border p-3 focus-visible:outline-2 focus-visible:outline-offset-2 ${target === index ? "border-ring" : "border-border"}`}>
          <p className="whitespace-pre-wrap [overflow-wrap:anywhere]">{paragraph}</p>
          {!readOnly && paragraphs.length > 1 && <div className="flex flex-wrap items-center gap-2">
            <span aria-hidden="true" data-journal-handle className="inline-flex size-9 touch-none cursor-grab select-none items-center justify-center rounded-lg border border-border active:cursor-grabbing"
              onPointerDown={(event) => {
                if (!event.isPrimary || event.button !== 0 || drag.current) return;
                event.currentTarget.setPointerCapture(event.pointerId);
                drag.current = { pointer: event.pointerId, from: index };
                setTarget(index);
              }}
              onPointerMove={(event) => {
                if (drag.current?.pointer === event.pointerId) setTarget(dropIndex(event));
              }}
              onPointerUp={(event) => {
                if (drag.current?.pointer !== event.pointerId) return;
                const to = dropIndex(event);
                const from = drag.current.from;
                resetDrag(event.pointerId);
                if (to !== undefined) move(from, to);
              }}
              onPointerCancel={(event) => resetDrag(event.pointerId)}
              onLostPointerCapture={(event) => resetDrag(event.pointerId)}>⠿</span>
            {([-1, 1] as const).map((step) => <Button key={step} type="button" size="sm" variant="outline" data-step={step}
              disabled={index + step < 0 || index + step >= paragraphs.length} onClick={() => move(index, index + step, step)}>
              {step < 0 ? (vi ? "Chuyển lên" : "Move up") : (vi ? "Chuyển xuống" : "Move down")}
              <span className="sr-only">{vi ? ` đoạn ${index + 1}` : ` paragraph ${index + 1}`}</span>
            </Button>)}
          </div>}
        </li>)}
      </ol>}
    {/* Alternate between mounted regions so identical messages still produce a new announcement. */}
    {[0, 1].map((channel) => <p key={channel} className="sr-only" aria-live="polite" aria-atomic="true">
      {lastMove?.channel === channel ? lastMove.message : ""}
    </p>)}
  </div>;
}
