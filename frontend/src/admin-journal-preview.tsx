import { useState } from "react";
import { Link, useParams } from "react-router";
import type { Locale } from "./api";
import { Label } from "./components/ui/label";
import { NativeSelect, NativeSelectOption } from "./components/ui/native-select";
import { JournalBody, JournalLoad, useJournal, type JournalPost, type Photo } from "./journal";

export function AdminJournalPreview({ locale }: { locale: Locale }) {
  const { slug } = useParams();
  const [language, setLanguage] = useState(locale);
  const vi = locale === "vi";
  const result = useJournal<JournalPost>(`/admin/journal/posts/${encodeURIComponent(slug ?? "")}`);
  const cover = result?.data?.cover;
  const photos = useJournal<Photo[]>(cover ? "/admin/journal/photos" : null);
  const previewCover = cover && photos?.data?.some((photo) => photo.product_id === cover.product_id && photo.url === cover.url) ? cover.url : null;
  const copy = result?.data?.[language];
  return <section className="space-y-5">
    <Link className="back-link" to={`/admin/journal/edit/${slug}`}>← {vi ? "Quay lại bài viết" : "Back to article editor"}</Link>
    <div className="flex flex-wrap items-end justify-between gap-3">
      <p className="eyebrow">{vi ? "Xem trước riêng tư" : "Private preview"}</p>
      <div>
        <Label htmlFor="journal-preview-language">{vi ? "Ngôn ngữ xem trước" : "Preview language"}</Label>
        <NativeSelect id="journal-preview-language" value={language} onChange={(event) => setLanguage(event.target.value === "vi" ? "vi" : "en")}>
          <NativeSelectOption lang="vi" value="vi">Tiếng Việt</NativeSelectOption>
          <NativeSelectOption lang="en" value="en">English</NativeSelectOption>
        </NativeSelect>
      </div>
    </div>
    {copy ? <div className="admin-panel" lang={language}>
      <JournalBody copy={{ ...copy, title: copy.title || (language === "vi" ? "Chưa có tiêu đề" : "Untitled") }} cover={previewCover} />
    </div> : <JournalLoad locale={locale} error={result?.error} />}
  </section>;
}
