import { Link } from "react-router";
import type { Locale } from "./api";
import { JournalLoad, useJournal, useJournalMetadata, type ArticleSummary } from "./journal";
import { photoSet } from "./media";
import { JournalShapes, Nothing } from "./states";

export function JournalList({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const title = vi ? "Nhật ký" : "Journal";
  const description = vi ? "Đọc các bài viết trong nhật ký Tori." : "Read the latest articles in the Tori journal.";
  const result = useJournal<ArticleSummary[]>(`/journal?locale=${locale}`);
  useJournalMetadata(title, description);
  return <section className="space-y-6">
    <h1>{title}</h1>
    {!result?.data ? <JournalLoad locale={locale} error={result?.error}><JournalShapes /></JournalLoad> : result.data.length === 0
      ? <Nothing next={<Link to="/bikes">{vi ? "Xem xe đạp" : "Shop bikes"}</Link>}>{vi ? "Chưa có bài viết." : "No articles yet."}</Nothing>
      : <ul className="journal-list">
        {result.data.map((post, index) => <li key={post.slug}>
          <Link className="journal-card" to={`/journal/${post.slug}`} aria-labelledby={`journal-${post.slug}`}>
            {post.cover_url
              ? <img src={post.cover_url} srcSet={photoSet(post.cover_url)} sizes="(max-width: 860px) 95vw, 50vw" alt="" width={1420} height={1000} referrerPolicy="no-referrer"
                className="journal-photo" loading={index < 2 ? "eager" : "lazy"} />
              : <span className="journal-photo" aria-hidden="true" />}
            <h2 id={`journal-${post.slug}`}>{post.title}</h2>
            <p>{post.description}</p>
          </Link>
        </li>)}
      </ul>}
  </section>;
}
