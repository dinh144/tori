import { useState, type CSSProperties, type ReactNode } from "react";
import { flushSync } from "react-dom";
import { Button } from "./components/ui/button";
import { show } from "./states";
import "./admin-directory.css";

/** Stands for the entry that is being added. No saved code is empty. */
export const NEW = "";

/** Whether the typed words are in one of the texts, with or without Vietnamese marks. */
export function matches(query: string, ...texts: string[]) {
  const fold = (text: string) => text.trim().toLowerCase().normalize("NFD").replace(/\p{M}/gu, "").replaceAll("đ", "d");
  return texts.some((text) => fold(text).includes(fold(query)));
}

/** Which entry is open. Closing one puts the focus back on the button that opened it. */
export function useDirectory() {
  const [open, setOpen] = useState<string | null>(null);
  const focus = (code: string) => document.getElementById(`entry-${code}`)?.focus();
  return {
    open,
    setOpen,
    close() {
      flushSync(() => setOpen(null));
      focus(open ?? NEW);
    },
    /** Opens an entry together with the change that puts it on the list, and moves the focus to its row. */
    openWith(code: string, change: () => void) {
      flushSync(() => { change(); setOpen(code); });
      focus(code);
    },
    removed() {
      flushSync(() => setOpen(null));
      focus(NEW);
    },
  };
}

export type DirectoryState = ReturnType<typeof useDirectory>;

export function AddButton({ directory, children }: { directory: DirectoryState; children: string }) {
  return directory.open === NEW ? null : <Button id={`entry-${NEW}`} onClick={() => directory.setOpen(NEW)}>{children}</Button>;
}

/** Rows that open one editor: below the row on a narrow page, beside the list on a wide one. The first cell is the name, the last the state. */
export function Directory<Row extends { code: string }>({ directory, rows, heads, cells, editor, create, empty }: {
  directory: DirectoryState; rows: Row[]; heads: string[]; cells: (row: Row) => ReactNode; editor: (row: Row) => ReactNode; create: ReactNode; empty: ReactNode;
}) {
  const { open, setOpen } = directory;
  return <div className="directory" style={{ "--rows": rows.length + 1, "--middle": heads.length - 2 } as CSSProperties}>
    {open === NEW && <div className="directory-editor">{create}</div>}
    {rows.length ? <>
      <div className="directory-heads" aria-hidden="true">{heads.map((head) => <span key={head}>{head}</span>)}</div>
      <ul>{rows.map((row) => <li key={row.code}>
        <button type="button" id={`entry-${row.code}`} className="directory-row" aria-expanded={open === row.code}
          onClick={() => setOpen(open === row.code ? null : row.code)}>{cells(row)}</button>
        {open === row.code && <div className="directory-editor" ref={show}>{editor(row)}</div>}
      </li>)}</ul>
    </> : empty}
  </div>;
}

export function StateBadge({ retired, vi }: { retired: boolean; vi: boolean }) {
  return <span className="service-badge" data-active={!retired}>{retired ? (vi ? "Đã ngừng dùng" : "Retired") : (vi ? "Đang dùng" : "Active")}</span>;
}
