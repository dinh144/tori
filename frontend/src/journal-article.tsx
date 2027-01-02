import { useState } from "react";
import { Link, useParams } from "react-router";
import type { Locale } from "./api";
import { Button } from "./components/ui/button";
import { Discussion } from "./discussion";
import { JournalBody, JournalLoad, useJournal, useJournalMetadata, type Article } from "./journal";
import { ArticleShape, PageHeader } from "./states";

export function JournalArticle({ locale }: { locale: Locale }) {
  const { slug } = useParams();
  const vi = locale === "vi";
  const title = vi ? "Nhật ký" : "Journal";
  const [attempt, setAttempt] = useState(0);
  const result = useJournal<Article>(`/journal/${encodeURIComponent(slug ?? "")}?locale=${locale}`, attempt);
  const missing = vi ? "Không tìm thấy bài viết" : "Article not found";
  useJournalMetadata(result?.data?.title ?? (result?.error === 404 ? missing : title),
    result?.data?.description ?? (vi ? "Nhật ký Tori." : "The Tori journal."));
  if (result?.error === 404) return <section className="journal-recovery">
    <PageHeader title={missing} description={vi ? "Hãy chọn bài khác trong nhật ký." : "Choose another story from the journal."} />
    <Button render={<Link to="/journal" />}>{vi ? "Xem nhật ký" : "Browse the journal"}</Button>
  </section>;
  if (!result?.data) return <section className="journal-recovery">
    {result?.error !== undefined && <PageHeader title={title} />}
    <JournalLoad locale={locale} error={result?.error} recovery={{
      pending: vi ? "Đang tải bài viết…" : "Loading article…",
      failed: vi ? "Không tải được bài viết" : "Couldn’t load the article",
      retry: () => setAttempt(value => value + 1),
    }}><ArticleShape /></JournalLoad>
  </section>;
  return <section className="space-y-5">
    <Link className="back-link" to="/journal">← {title}</Link>
    <JournalBody copy={result.data} cover={result.data.cover_url} />
    {slug && <Discussion key={slug} topic="journal" id={slug} locale={locale} />}
  </section>;
}
