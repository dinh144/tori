import { useState } from "react";
import { Link } from "react-router";
import type { Locale } from "./api";
import { Button } from "./components/ui/button";
import { JournalLoad, useJournal, useJournalMetadata, type ArticleSummary } from "./journal";
import { photoSet } from "./media";
import { JournalShapes, Nothing, PageHeader } from "./states";

export function JournalList({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const title = vi ? "Nhật ký Tori" : "Tori journal";
  const description = vi ? "Đọc các bài viết trong nhật ký Tori." : "Read the latest articles in the Tori journal.";
  const [attempt, setAttempt] = useState(0);
  const result = useJournal<ArticleSummary[]>(`/journal?locale=${locale}`, attempt);
  useJournalMetadata(vi ? "Nhật ký" : "Journal", description);
  return <section>
    <PageHeader title={title} />
    {!result?.data ? <JournalLoad locale={locale} error={result?.error} recovery={{
      pending: vi ? "Đang tải bài viết…" : "Loading articles…",
      failed: vi ? "Không tải được nhật ký" : "Couldn’t load the journal",
      retry: () => setAttempt(value => value + 1),
    }}><JournalShapes /></JournalLoad> : result.data.length === 0
      ? <Nothing next={<Button render={<Link to="/bikes" />}>{vi ? "Xem xe đạp" : "Browse bikes"}</Button>}>{vi ? "Chưa có bài viết." : "No articles yet."}</Nothing>
      : <ul className="journal-list">
        {result.data.map((post, index) => <li className="journal-card" key={post.slug}>
          <div className="journal-card-copy">
            <Link to={`/journal/${post.slug}`} aria-label={vi ? `Đọc bài ${post.title}` : `Read ${post.title}`}
              aria-describedby={post.description ? `journal-summary-${post.slug}` : undefined}>
              <h2>{post.title}</h2>
              {post.cover_url && <img src={post.cover_url} srcSet={photoSet(post.cover_url)} sizes="(min-width: 1024px) 160px, 88px" alt=""
                width={1420} height={1000} referrerPolicy="no-referrer" loading={index < 2 ? "eager" : "lazy"} />}
            </Link>
            {post.description && <p id={`journal-summary-${post.slug}`}>{post.description}</p>}
          </div>
        </li>)}
      </ul>}
  </section>;
}
