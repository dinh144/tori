import { useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router";
import type { Locale } from "./api";
import { AdminJournalBody } from "./admin-journal-body";
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle, AlertDialogTrigger } from "./components/ui/alert-dialog";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { Label } from "./components/ui/label";
import { NativeSelect, NativeSelectOption } from "./components/ui/native-select";
import { Textarea } from "./components/ui/textarea";
import { JournalLoad, journalState, useJournal, type Cover, type JournalCopy, type JournalPost, type Photo } from "./journal";
import { request, RequestError } from "./staff-request";
import { WaitButton } from "./states";

const emptyCopy: JournalCopy = { title: "", description: "", body: "" };
const emptyDraft: JournalPost = { slug: "", state: "draft", revision: 0, vi: emptyCopy, en: emptyCopy, cover: null };
const fields = [
  { name: "title", limit: 180, vi: "Tiêu đề", en: "Title" },
  { name: "description", limit: 320, vi: "Mô tả", en: "Description" },
  { name: "body", limit: 30000, vi: "Nội dung", en: "Body" },
] as const;

function coverKey(cover: Cover | null) {
  return cover ? `${cover.product_id}:${cover.url}` : "";
}

function Editor({ locale, initial }: { locale: Locale; initial: JournalPost }) {
  const vi = locale === "vi";
  const navigate = useNavigate();
  const [saved, setSaved] = useState(initial);
  const [draft, setDraft] = useState(initial);
  const [busy, setBusy] = useState(false);
  const [archiveOpen, setArchiveOpen] = useState(false);
  const [status, setStatus] = useState<{ message: string; error?: boolean }>();
  const photos = useJournal<Photo[]>(draft.state === "draft" || draft.cover ? "/admin/journal/photos" : null);
  const creating = !saved.revision;
  const editable = saved.state === "draft";
  const dirty = draft !== saved;
  const selection = coverKey(draft.cover);
  const photo = photos?.data?.find((entry) => coverKey(entry) === selection);
  const complete = ([draft.vi, draft.en]).every((copy) => fields.every(({ name }) => copy[name].trim()));
  const path = `/admin/journal/posts/${saved.slug}`;
  const archive = vi ? "Lưu trữ" : "Archive";

  async function mutate(action: "save" | "publish" | "unpublish" | "archive") {
    setBusy(true);
    setStatus(undefined);
    try {
      const content = { vi: draft.vi, en: draft.en, cover: draft.cover };
      const next = action === "save"
        ? await request<JournalPost>(creating ? "/admin/journal/posts" : path, {
            method: creating ? "POST" : "PUT",
            body: JSON.stringify(creating ? { ...content, slug: draft.slug } : { ...content, revision: saved.revision }),
          })
        : await request<JournalPost>(`${path}/${action}`, { method: "POST", body: JSON.stringify({ revision: saved.revision }) });
      if (creating) {
        void navigate(`/admin/journal/edit/${next.slug}`, { replace: true });
      } else {
        setSaved(next);
        setDraft(next);
        setStatus({ message: action === "save" ? (vi ? "Đã lưu bản nháp." : "Draft saved.") : journalState(locale, next.state) });
      }
    } catch (error) {
      let message = vi ? "Không thể cập nhật bài viết. Hãy thử lại." : "Could not update the article. Try again.";
      if (error instanceof RequestError && error.status === 409) {
        message = creating ? (vi ? "Đường dẫn này đã tồn tại." : "This slug is already used.")
          : (vi ? "Bài viết đã thay đổi. Hãy tải lại trang." : "This article changed. Reload the page before trying again.");
      }
      if (error instanceof RequestError && error.status === 422) {
        message = vi ? "Kiểm tra nội dung và chọn ảnh sản phẩm còn khả dụng." : "Check the text and choose an available product photo.";
      }
      setStatus({ message, error: true });
    } finally {
      setBusy(false);
      setArchiveOpen(false);
    }
  }

  function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (editable && !busy) void mutate("save");
  }

  return <section className="space-y-4">
    <Link className="back-link" to="/admin/journal">← {vi ? "Nhật ký" : "Journal"}</Link>
    <h1>{creating ? (vi ? "Tạo bản nháp" : "New draft") : (vi ? "Bài viết nhật ký" : "Journal article")}</h1>
    {!creating && <p className="eyebrow">{journalState(locale, saved.state)}</p>}
    <form className="admin-panel max-w-4xl space-y-5" onSubmit={save}>
      <div>
        <Label htmlFor="journal-slug">{vi ? "Đường dẫn" : "Slug"}</Label>
        <Input id="journal-slug" value={draft.slug} onChange={(event) => setDraft({ ...draft, slug: event.target.value })}
          pattern="[a-z0-9]+(-[a-z0-9]+)*" maxLength={100} required readOnly={!creating || busy} aria-describedby={creating ? "journal-slug-help" : undefined} />
        {creating && <p id="journal-slug-help" className="mt-1 text-sm text-muted-foreground">
          {vi ? "Dùng chữ thường không dấu, chữ số và dấu gạch ngang. Không thể đổi sau khi lưu." : "Use lowercase letters, digits, and hyphens. The slug cannot change after saving."}
        </p>}
      </div>
      {saved.state === "published" && <p className="notice" data-tone="info">{vi
        ? "Bài đang công khai. Hãy gỡ xuất bản để sửa, rồi xuất bản lại khi xong."
        : "This article is public. Unpublish it to edit, then publish it again when ready."}</p>}
      <div className="grid min-w-0 gap-5 lg:grid-cols-2">
        {(["vi", "en"] as const).map((language) => <fieldset key={language} lang={language} className="min-w-0">
          <legend>{language === "vi" ? "Tiếng Việt" : "English"}</legend>
          {fields.map(({ name, limit, ...label }) => {
            if (name === "body") return <AdminJournalBody key={name} language={language} limit={limit}
              readOnly={!editable || busy} value={draft[language].body} onChange={(body) => setDraft((current) => ({
                ...current, [language]: { ...current[language], body },
              }))} />;
            const id = `journal-${language}-${name}`;
            const control = {
              id, maxLength: limit, readOnly: !editable || busy, value: draft[language][name],
              onChange: (event: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => setDraft({
                ...draft, [language]: { ...draft[language], [name]: event.target.value },
              }),
            };
            return <div key={name} className="mb-3">
              <Label htmlFor={id}>{label[language]}</Label>
              {name === "title" ? <Input {...control} /> : <Textarea {...control} rows={2} />}
            </div>;
          })}
        </fieldset>)}
      </div>
      <div>
        <Label htmlFor="journal-cover">{vi ? "Ảnh bìa sản phẩm" : "Product cover photo"}</Label>
        <NativeSelect id="journal-cover" aria-describedby="journal-cover-help" value={selection} disabled={!editable || busy || (!photos?.data && !draft.cover)} onChange={(event) => {
          const pick = photos?.data?.find((entry) => coverKey(entry) === event.target.value);
          setDraft({ ...draft, cover: pick ? { product_id: pick.product_id, url: pick.url } : null });
        }}>
          <NativeSelectOption value="">{vi ? "Không có ảnh bìa" : "No cover photo"}</NativeSelectOption>
          {selection && !photo && <NativeSelectOption value={selection}>{vi ? "Ảnh đã chọn (chưa xác minh)" : "Selected photo (not verified)"}</NativeSelectOption>}
          {photos?.data?.map((entry, index, entries) => <NativeSelectOption key={coverKey(entry)} value={coverKey(entry)}>
            {entry.product_slug} · {index - entries.findIndex((other) => other.product_id === entry.product_id) + 1}
          </NativeSelectOption>)}
        </NativeSelect>
        <p id="journal-cover-help" className="mt-1 text-sm text-muted-foreground">
          {vi ? "Sau khi xuất bản, bài viết sẽ xuất hiện trên trang của sản phẩm trong ảnh và các sản phẩm cùng danh mục." : "After publication, the article appears on the page for the product shown and on other product pages in its category."}
        </p>
        {photo && <img src={photo.url} alt="" referrerPolicy="no-referrer" className="mt-3 max-h-40 max-w-full rounded-lg object-contain" />}
        {editable && photos?.error !== undefined && <p role="alert">{vi ? "Không tải được ảnh sản phẩm." : "Could not load product photos."}</p>}
      </div>
      {editable && <p className="text-sm text-muted-foreground">{vi ? "Dùng văn bản thuần. Cần đủ tiêu đề, mô tả và nội dung bằng cả hai ngôn ngữ để xuất bản." : "Use plain text. Publishing requires a title, description, and body in both languages."}</p>}
      <div className="flex flex-wrap items-center gap-3">
        {editable && <WaitButton type="submit" busy={busy} disabled={(!dirty && !creating)}>{vi ? "Lưu bản nháp" : "Save draft"}</WaitButton>}
        {!creating && !dirty && <Link to={`/admin/journal/preview/${saved.slug}`}>{vi ? "Xem trước" : "Preview"}</Link>}
        {!creating && editable && <WaitButton type="button" variant="outline" busy={busy} disabled={dirty || !complete || (!!draft.cover && !photo)} onClick={() => void mutate("publish")}>{vi ? "Xuất bản" : "Publish"}</WaitButton>}
        {saved.state === "published" && <WaitButton type="button" variant="outline" busy={busy} onClick={() => void mutate("unpublish")}>{vi ? "Gỡ xuất bản" : "Unpublish"}</WaitButton>}
        {!creating && saved.state !== "archived" && <AlertDialog open={archiveOpen} onOpenChange={setArchiveOpen}>
          <AlertDialogTrigger render={<Button type="button" variant="outline" disabled={dirty || busy} />}>{archive}</AlertDialogTrigger>
          <AlertDialogContent>
            <AlertDialogHeader>
              <AlertDialogTitle>{vi ? "Lưu trữ bài viết?" : "Archive this article?"}</AlertDialogTitle>
              <AlertDialogDescription>{vi ? "Bài viết không còn công khai và không thể chỉnh sửa hoặc xuất bản lại." : "The article will no longer be public and cannot be edited or republished."}</AlertDialogDescription>
            </AlertDialogHeader>
            <AlertDialogFooter>
              <AlertDialogCancel disabled={busy}>{vi ? "Hủy" : "Cancel"}</AlertDialogCancel>
              <AlertDialogAction type="button" disabled={busy} onClick={() => void mutate("archive")}>{archive}</AlertDialogAction>
            </AlertDialogFooter>
          </AlertDialogContent>
        </AlertDialog>}
      </div>
      {dirty && !creating && <p className="text-sm text-muted-foreground">{vi ? "Lưu thay đổi trước khi xem trước hoặc xuất bản." : "Save your changes before previewing or publishing."}</p>}
      {status && <p role={status.error ? "alert" : "status"} className="notice" data-tone={status.error ? undefined : "success"}>{status.message}</p>}
    </form>
  </section>;
}

export function AdminJournalEditor({ locale }: { locale: Locale }) {
  const { slug } = useParams();
  const result = useJournal<JournalPost>(slug ? `/admin/journal/posts/${encodeURIComponent(slug)}` : null);
  if (slug && !result?.data) return <JournalLoad locale={locale} error={result?.error} />;
  return <Editor key={slug ?? ""} locale={locale} initial={result?.data ?? emptyDraft} />;
}
