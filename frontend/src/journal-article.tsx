import { Link, useParams } from "react-router";
import type { Locale } from "./api";
import { Discussion } from "./discussion";
import { JournalBody, JournalLoad, useJournal, useJournalMetadata, type Article } from "./journal";
import { ArticleShape } from "./states";

export function JournalArticle({ locale }: { locale: Locale }) {
  const { slug } = useParams();
  const vi = locale === "vi";
  const title = vi ? "Nhật ký" : "Journal";
  const result = useJournal<Article>(`/journal/${encodeURIComponent(slug ?? "")}?locale=${locale}`);
  const missing = result?.error === 404 ? (vi ? "Không tìm thấy bài viết" : "Article not found") : title;
  useJournalMetadata(result?.data?.title ?? missing, result?.data?.description ?? (vi ? "Nhật ký Tori." : "The Tori journal."));
  return <section className="space-y-5">
    <Link className="back-link" to="/journal">← {title}</Link>
    {result?.error !== undefined && <h1>{missing}</h1>}
    {result?.data ? <JournalBody copy={result.data} cover={result.data.cover_url} /> : <JournalLoad locale={locale} error={result?.error}><ArticleShape /></JournalLoad>}
    {result?.data && slug && <Discussion key={slug} topic="journal" id={slug} locale={locale} />}
  </section>;
}
