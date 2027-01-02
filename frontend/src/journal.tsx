import { useEffect, useState } from "react";
import type { ReactNode } from "react";
import { Link } from "react-router";
import type { Locale } from "./api";
import { Button } from "./components/ui/button";
import { photoSet } from "./media";
import { request, RequestError } from "./staff-request";
import { ErrorState, Loading } from "./states";
import "./journal.css";

export type JournalCopy = { title: string; description: string; body: string };
export type Cover = { product_id: number; url: string };
export type Photo = Cover & { product_slug: string };
export type JournalState = "draft" | "published" | "archived";
export type JournalPost = {
  slug: string; state: JournalState; revision: number; vi: JournalCopy; en: JournalCopy; cover: Cover | null;
};
export type JournalRow = Pick<JournalPost, "slug" | "state"> & { title_vi: string; title_en: string };
export type ArticleSummary = Pick<JournalCopy, "title" | "description"> & { slug: string; published_at: string; cover_url: string | null };
export type Article = ArticleSummary & Pick<JournalCopy, "body">;

export function useJournal<T>(path: string | null, attempt = 0) {
  const [result, setResult] = useState<{ path: string; attempt: number; data?: T; error?: number }>();
  useEffect(() => {
    if (!path) return;
    const controller = new AbortController();
    void request<T>(path, { signal: controller.signal, cache: "no-store" }).then((data) => {
      if (!controller.signal.aborted) setResult({ path, attempt, data });
    }, (error: unknown) => {
      if (!controller.signal.aborted) setResult({ path, attempt, error: error instanceof RequestError ? error.status : 0 });
    });
    return () => controller.abort();
  }, [path, attempt]);
  return result?.path === path && result.attempt === attempt ? result : undefined;
}

export function JournalLoad({ locale, error, children, recovery }: {
  locale: Locale; error?: number; children?: ReactNode;
  recovery?: { pending: string; failed: string; retry: () => void };
}) {
  const vi = locale === "vi";
  if (recovery) return error === undefined ? <>
    <p role="status" className="sr-only">{recovery.pending}</p>
    <div className="loading" aria-hidden="true">{children}</div>
  </> : <ErrorState title={recovery.failed} action={<Button onClick={recovery.retry}>{vi ? "Thử lại" : "Try again"}</Button>} />;
  if (error === 404) return <p role="status">{vi ? "Không tìm thấy bài viết." : "Article not found."}</p>;
  if (error !== undefined) return <p role="alert">{vi ? "Không tải được nhật ký. Hãy tải lại trang." : "Could not load the journal. Reload the page to try again."}</p>;
  return <Loading locale={locale}>{children}</Loading>;
}

export function journalState(locale: Locale, state: JournalState) {
  return locale === "vi" ? { draft: "Bản nháp", published: "Đã xuất bản", archived: "Đã lưu trữ" }[state]
    : { draft: "Draft", published: "Published", archived: "Archived" }[state];
}

export function useJournalMetadata(title: string, description: string) {
  useEffect(() => {
    document.title = `${title} | Tori`;
    document.querySelector('meta[name="description"]')?.setAttribute("content", description);
  }, [title, description]);
}

// Only [text](/page) and [text](https://…) become links; everything else stays plain text.
function linked(line: string) {
  return line.split(/(\[[^\]]+\]\((?:\/(?!\/)|https:\/\/)[^\s()]*\))/).map((part, i) => {
    if (i % 2 === 0) return part;
    const [, label, url] = /^\[([^\]]+)\]\((.+)\)$/.exec(part)!;
    return url.startsWith("/")
      ? <Link key={i} className="underline" to={url}>{label}</Link>
      : <a key={i} className="underline" href={url} rel="noreferrer">{label}</a>;
  });
}

// "## " is a heading and a run of "- " lines is a list; other lines keep their breaks.
function blocks(body: string) {
  const found: ReactNode[] = [];
  let kind = "text";
  let lines: string[] = [];
  const close = () => {
    const key = found.length;
    if (kind === "list") found.push(<ul key={key}>{lines.map((line, i) => <li key={i}>{linked(line)}</li>)}</ul>);
    else {
      const text = lines.join("\n").replace(/^\n+|\n+$/g, "");
      if (text) found.push(<p key={key} className="whitespace-pre-wrap">{linked(text)}</p>);
    }
    lines = [];
  };
  for (const line of body.split(/\r?\n/)) {
    const next = line.startsWith("- ") ? "list" : "text";
    if (next !== kind || line.startsWith("## ")) close();
    kind = next;
    if (line.startsWith("## ")) found.push(<h2 key={found.length}>{line.slice(3)}</h2>);
    else lines.push(next === "list" ? line.slice(2) : line);
  }
  close();
  return found;
}

export function JournalBody({ copy, cover }: { copy: JournalCopy; cover?: string | null }) {
  return <article className="journal-article" data-cover={cover ? "" : undefined}>
    <header>
      <h1>{copy.title}</h1>
      {copy.description && <p>{copy.description}</p>}
    </header>
    {cover && <img src={cover} srcSet={photoSet(cover)} sizes="(max-width: 860px) 95vw, 50vw" alt="" width={1420} height={1000} referrerPolicy="no-referrer" className="journal-photo" />}
    <div className="journal-body">{blocks(copy.body)}</div>
  </article>;
}
