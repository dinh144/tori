import { useRef, useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router";
import type { Locale } from "./api";
import { AdminJournalBody } from "./admin-journal-body";
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle, AlertDialogTrigger } from "./components/ui/alert-dialog";
import { Badge } from "./components/ui/badge";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { Label } from "./components/ui/label";
import { NativeSelect, NativeSelectOption } from "./components/ui/native-select";
import { Textarea } from "./components/ui/textarea";
import { JournalBody, JournalLoad, journalState, useJournal, type Cover, type JournalCopy, type JournalPost, type Photo } from "./journal";
import { request, RequestError } from "./staff-request";
import { PageHeader, show, WaitButton } from "./states";
import "./admin-journal-editor.css";

const emptyCopy: JournalCopy = { title: "", description: "", body: "" };
const emptyDraft: JournalPost = { slug: "", state: "draft", revision: 0, vi: emptyCopy, en: emptyCopy, cover: null };
const fields = [
  { name: "title", limit: 180, vi: "Tiêu đề", en: "Title" },
  { name: "description", limit: 320, vi: "Mô tả", en: "Description" },
  { name: "body", limit: 30000, vi: "Nội dung", en: "Body" },
] as const;
const languages = [["vi", "Tiếng Việt"], ["en", "English"]] as const;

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
  const [language, setLanguage] = useState(locale);
  const [slugError, setSlugError] = useState<string>();
  const [status, setStatus] = useState<{ message: string; error?: boolean; changed?: boolean }>();
  const heading = useRef<HTMLHeadingElement>(null);
  const slugInput = useRef<HTMLInputElement>(null);
  const photos = useJournal<Photo[]>(draft.state === "draft" || draft.cover ? "/admin/journal/photos" : null);
  const creating = !saved.revision;
  const editable = saved.state === "draft";
  const dirty = draft !== saved;
  const selection = coverKey(draft.cover);
  const photo = photos?.data?.find((entry) => coverKey(entry) === selection);
  const missing = languages.flatMap(([code, name]) => fields.filter((field) => !draft[code][field.name].trim())
    .map((field) => `${field[locale].toLowerCase()} (${name})`));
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
        if (next.state !== saved.state) heading.current?.focus();
      }
    } catch (error) {
      const code = error instanceof RequestError ? error.status : 0;
      if (creating && code === 409) {
        refuseSlug(vi ? "Đường dẫn này đã được dùng." : "This slug is already taken.");
        return;
      }
      setStatus({
        error: true,
        changed: code === 409,
        message: code === 409 ? (vi ? "Bài viết đã thay đổi. Phần bạn đang viết vẫn còn ở đây. Mở phiên bản mới và chép phần cần giữ sang đó." : "This article changed. Your text is still here. Open the latest version and copy over what you want to keep.")
          : code === 422 ? (vi ? "Kiểm tra nội dung và chọn ảnh sản phẩm còn khả dụng." : "Check the text and choose an available product photo.")
          : vi ? "Không thể cập nhật bài viết. Hãy thử lại." : "Could not update the article. Try again.",
      });
    } finally {
      setBusy(false);
      setArchiveOpen(false);
    }
  }

  function refuseSlug(message: string) {
    setSlugError(message);
    slugInput.current?.focus();
  }

  function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!editable || busy) return;
    if (creating && !draft.slug) return refuseSlug(vi ? "Nhập đường dẫn bài viết." : "Enter the article slug.");
    if (creating && !slugInput.current?.validity.valid) return refuseSlug(vi ? "Chỉ dùng chữ thường không dấu, chữ số và dấu gạch ngang." : "Use only lowercase letters, digits and hyphens.");
    void mutate("save");
  }

  const copy = draft[language];
  const message = status && <div role={status.error ? "alert" : "status"} ref={show} className="notice" data-tone={status.error ? undefined : "success"}>
    <p>{status.message}</p>
    {status.changed && <a href={`/admin/journal/edit/${saved.slug}`} target="_blank" rel="noreferrer">{vi ? "Mở phiên bản mới ở thẻ khác" : "Open the latest version in a new tab"}</a>}
  </div>;
  const languageButtons = <div role="group" aria-label={vi ? "Ngôn ngữ bài viết" : "Article language"} className="toolbar journal-languages">
    {languages.map(([code, name]) => <Button key={code} type="button" variant="outline" lang={code} aria-pressed={language === code} onClick={() => setLanguage(code)}>{name}</Button>)}
  </div>;

  return <section className="journal-editor">
    <Link className="back-link" to="/admin/journal">← {vi ? "Nhật ký" : "Journal"}</Link>
    <PageHeader headingRef={heading} title={creating ? (vi ? "Tạo bản nháp" : "New draft") : (vi ? "Bài viết nhật ký" : "Journal article")}
      action={editable ? undefined : <div className="toolbar">
        <Button render={<Link to={`/admin/journal/preview/${saved.slug}`} />}>{vi ? "Xem trước" : "Preview"}</Button>
        {saved.state === "published" && <WaitButton type="button" variant="outline" busy={busy} onClick={() => void mutate("unpublish")}>{vi ? "Gỡ xuất bản" : "Unpublish"}</WaitButton>}
      </div>} />
    {!creating && <p className="journal-address">
      <Badge variant={saved.state === "published" ? "success" : "secondary"}>{journalState(locale, saved.state)}</Badge>
      <span><span className="sr-only">{vi ? "Đường dẫn: " : "Slug: "}</span>/journal/{saved.slug}</span>
    </p>}
    {saved.state === "published" && <p>{vi
      ? "Bài đang công khai. Hãy gỡ xuất bản để sửa, rồi xuất bản lại khi xong."
      : "This article is public. Unpublish it to edit, then publish it again when ready."}</p>}
    {saved.state === "archived" && <p>{vi ? "Bài đã lưu trữ chỉ để đọc." : "An archived article is read-only."}</p>}

    {!editable ? <>
      {message}
      {languageButtons}
      <div className="admin-panel" lang={language}>
        {fields.some(({ name }) => copy[name].trim())
          ? <JournalBody copy={{ ...copy, title: copy.title || (language === "vi" ? "Chưa có tiêu đề" : "Untitled") }} cover={photo?.url} />
          : <p lang={locale}>{vi ? "Chưa có nội dung cho ngôn ngữ này." : "No content in this language yet."}</p>}
      </div>
    </> : <form noValidate onSubmit={save}>
      {creating && <div className="admin-panel">
        <Label htmlFor="journal-slug">{vi ? "Đường dẫn" : "Slug"}</Label>
        <Input ref={slugInput} id="journal-slug" value={draft.slug} error={slugError} autoCapitalize="none" spellCheck={false}
          onChange={(event) => { setDraft({ ...draft, slug: event.target.value }); setSlugError(undefined); }}
          pattern="[a-z0-9]+(-[a-z0-9]+)*" maxLength={100} required readOnly={busy} aria-describedby="journal-slug-help" />
        <p id="journal-slug-help" className="journal-hint">
          {vi ? "Dùng chữ thường không dấu, chữ số và dấu gạch ngang. Không thể đổi sau khi lưu." : "Use lowercase letters, digits, and hyphens. The slug cannot change after saving."}
        </p>
      </div>}
      {languageButtons}
      <div className="journal-columns">
        {languages.map(([code, title]) => <fieldset key={code} lang={code} className="admin-panel" data-shown={language === code || undefined}>
          <legend className="sr-only">{title}</legend>
          <h2 aria-hidden="true">{title}</h2>
          {fields.map(({ name, limit, ...label }) => {
            if (name === "body") return <AdminJournalBody key={name} language={code} limit={limit}
              readOnly={busy} value={draft[code].body} onChange={(body) => setDraft((current) => ({
                ...current, [code]: { ...current[code], body },
              }))} />;
            const id = `journal-${code}-${name}`;
            const control = {
              id, maxLength: limit, readOnly: busy, value: draft[code][name],
              onChange: (event: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => setDraft({
                ...draft, [code]: { ...draft[code], [name]: event.target.value },
              }),
            };
            return <div key={name}>
              <Label htmlFor={id}>{label[code]}</Label>
              {name === "title" ? <Input {...control} /> : <Textarea {...control} rows={2} />}
            </div>;
          })}
        </fieldset>)}
      </div>
      <p className="journal-hint">{vi ? "Dùng văn bản thuần. Cần đủ tiêu đề, mô tả và nội dung bằng cả hai ngôn ngữ để xuất bản." : "Use plain text. Publishing requires a title, description, and body in both languages."}</p>
      <div className="admin-panel journal-cover">
        <div>
          <Label htmlFor="journal-cover">{vi ? "Ảnh bìa sản phẩm" : "Product cover photo"}</Label>
          <NativeSelect id="journal-cover" aria-describedby="journal-cover-help" value={selection} disabled={busy || (!photos?.data && !draft.cover)} onChange={(event) => {
            const pick = photos?.data?.find((entry) => coverKey(entry) === event.target.value);
            setDraft({ ...draft, cover: pick ? { product_id: pick.product_id, url: pick.url } : null });
          }}>
            <NativeSelectOption value="">{photos ? (vi ? "Không có ảnh bìa" : "No cover photo") : (vi ? "Đang tải ảnh bìa…" : "Loading covers…")}</NativeSelectOption>
            {selection && !photo && <NativeSelectOption value={selection}>{vi ? "Ảnh đã chọn (chưa xác minh)" : "Selected photo (not verified)"}</NativeSelectOption>}
            {photos?.data?.map((entry, index, entries) => <NativeSelectOption key={coverKey(entry)} value={coverKey(entry)}>
              {entry.product_slug} · {index - entries.findIndex((other) => other.product_id === entry.product_id) + 1}
            </NativeSelectOption>)}
          </NativeSelect>
          <p id="journal-cover-help" className="journal-hint">
            {vi ? "Sau khi xuất bản, bài viết sẽ xuất hiện trên trang của sản phẩm trong ảnh và các sản phẩm cùng danh mục." : "After publication, the article appears on the page for the product shown and on other product pages in its category."}
          </p>
          {photos?.error !== undefined && <p role="alert">{vi ? "Không tải được ảnh sản phẩm." : "Could not load product photos."}</p>}
        </div>
        {photo && <img src={photo.url} alt="" referrerPolicy="no-referrer" />}
      </div>
      {!creating && (dirty || missing.length > 0) && <p className="journal-hint">{dirty
        ? vi ? "Lưu thay đổi trước khi xem trước hoặc xuất bản." : "Save your changes before previewing or publishing."
        : `${vi ? "Còn thiếu để xuất bản: " : "Missing before publishing: "}${missing.join(", ")}.`}</p>}
      {message}
      <div className="toolbar">
        <WaitButton type="submit" busy={busy} disabled={!dirty && !creating}>{vi ? "Lưu bản nháp" : "Save draft"}</WaitButton>
        {!creating && <WaitButton type="button" variant="outline" busy={busy} disabled={dirty || missing.length > 0 || (!!draft.cover && !photo)} onClick={() => void mutate("publish")}>{vi ? "Xuất bản" : "Publish"}</WaitButton>}
        {!creating && !dirty && <Button variant="outline" render={<Link to={`/admin/journal/preview/${saved.slug}`} />}>{vi ? "Xem trước" : "Preview"}</Button>}
      </div>
    </form>}

    {!creating && saved.state !== "archived" && <div className="journal-archive">
      <p className="journal-hint">{vi ? "Lưu trữ gỡ hẳn bài khỏi trang và khóa nội dung." : "Archiving takes the article off the site for good and locks its text."}</p>
      <AlertDialog open={archiveOpen} onOpenChange={setArchiveOpen}>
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
      </AlertDialog>
    </div>}
  </section>;
}

export function AdminJournalEditor({ locale }: { locale: Locale }) {
  const { slug } = useParams();
  const result = useJournal<JournalPost>(slug ? `/admin/journal/posts/${encodeURIComponent(slug)}` : null);
  if (slug && !result?.data) return <JournalLoad locale={locale} error={result?.error} />;
  return <Editor key={slug ?? ""} locale={locale} initial={result?.data ?? emptyDraft} />;
}
