import { useState, type FormEvent } from "react";
import type { Locale } from "./api";
import { AddButton, Directory, useDirectory } from "./admin-directory";
import { ConfirmButton } from "./confirm-button";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { Textarea } from "./components/ui/textarea";
import { VoteCount, VotePhoto, voteState, type VoteItem } from "./launch-votes";
import { request, RequestError, useAdminData } from "./staff-request";
import { saved } from "./staff-saved";
import { ErrorState, Loading, PageHeader, WaitButton } from "./states";
import "./admin-launch.css";

const path = "/admin/launch/items";

export function AdminLaunch({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const { data, error, setData } = useAdminData<VoteItem[]>(path);
  const directory = useDirectory(locale);
  const [busy, setBusy] = useState("");
  const [problem, setProblem] = useState<{ key: string; text: string }>();
  const failed = (key: string) => problem?.key === key ? problem.text : undefined;

  async function reload() {
    try {
      setData(await request<VoteItem[]>(path));
    } catch { /* The page already says that loading failed. */ }
  }

  async function send(key: string, address: string, options: RequestInit, done: string) {
    if (!data || busy) return;
    setBusy(key);
    setProblem(undefined);
    try {
      const item = await request<VoteItem>(address, options);
      const show = () => setData(data.some(({ id }) => id === item.id) ? data.map((one) => one.id === item.id ? item : one) : [item, ...data]);
      // All but a new photo take away the button that had the focus.
      if (key.startsWith("photo-")) show();
      else directory.openWith(item.id, show);
      saved(done);
    } catch (failure) {
      const status = failure instanceof RequestError ? failure.status : 0;
      setProblem({ key, text: status === 409 ? vi ? "Mục này đã thay đổi. Hãy tải lại trang." : "This item changed. Reload the page."
        : status === 413 ? vi ? "Ảnh vượt quá 8 MB." : "The photo is larger than 8 MB."
        : status === 415 || status === 422 ? vi ? "Chưa lưu: hãy kiểm tra nội dung hoặc dùng ảnh JPEG, PNG." : "Not saved: check the text, or use a JPEG or PNG photo."
        : key.startsWith("open-") ? vi ? "Chưa xác nhận được việc mở bình chọn. Hãy tải lại trang để kiểm tra trạng thái." : "Opening is unconfirmed. Reload the page to check the voting status."
        : vi ? "Chưa lưu được. Hãy thử lại." : "Could not save. Try again." });
    } finally {
      setBusy("");
    }
  }

  const values = (form: HTMLFormElement) => Object.fromEntries([...new FormData(form)].map(([name, value]) => [name, String(value).trim()]));

  function add(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void send("add", path, { method: "POST", body: JSON.stringify(values(event.currentTarget)) }, vi ? "Đã lưu bản nháp." : "Draft saved.");
  }

  function decline(event: FormEvent<HTMLFormElement>, id: string) {
    event.preventDefault();
    void send(`declined-${id}`, `${path}/${id}/close`, { method: "POST", body: JSON.stringify({ outcome: "declined", ...values(event.currentTarget) }) }, vi ? "Đã đóng mục." : "Item closed.");
  }

  const create = <form className="admin-panel" onSubmit={add}>
    <h2>{data?.length ? vi ? "Bản nháp mới" : "New draft" : vi ? "Chưa có mục bình chọn. Tạo mục đầu tiên." : "No voting items yet. Create the first one."}</h2>
    <div className="launch-fields">
      <label>{vi ? "Tên tiếng Việt" : "Name in Vietnamese"}<Input name="name_vi" autoFocus={!!data?.length} required maxLength={120} /></label>
      <label>{vi ? "Tên tiếng Anh" : "Name in English"}<Input name="name_en" required maxLength={120} /></label>
      <label>{vi ? "Giới thiệu tiếng Việt" : "Introduction in Vietnamese"}<Textarea name="intro_vi" required maxLength={500} rows={3} /></label>
      <label>{vi ? "Giới thiệu tiếng Anh" : "Introduction in English"}<Textarea name="intro_en" required maxLength={500} rows={3} /></label>
    </div>
    <p className="launch-note">{vi ? "Khách chưa thấy bản nháp. Thêm ảnh và mở bình chọn ở bước sau." : "Customers do not see a draft. Add a photo and open voting in the next step."}</p>
    <div className="directory-actions">
      <WaitButton type="submit" busy={busy === "add"} disabled={!!busy} error={failed("add")}>{vi ? "Lưu bản nháp" : "Save draft"}</WaitButton>
      {!!data?.length && <Button type="button" variant="ghost" onClick={directory.close}>{vi ? "Hủy" : "Cancel"}</Button>}
    </div>
  </form>;

  function editor(item: VoteItem) {
    const name = item[`name_${locale}`];
    return <div className="admin-panel launch-item">
      <VotePhoto item={item} locale={locale} />
      <h2>{name}</h2>
      <VoteCount item={item} locale={locale} />
      <dl>
        <dt>Tiếng Việt</dt><dd lang="vi"><strong>{item.name_vi}</strong><br />{item.intro_vi}</dd>
        <dt>English</dt><dd lang="en"><strong>{item.name_en}</strong><br />{item.intro_en}</dd>
      </dl>
      {item.state === "declined" && <p>{vi ? "Lý do: " : "Reason: "}{item[`reason_${locale}`]}</p>}
      {!["stocked", "declined"].includes(item.state) && <label>{vi ? "Ảnh JPEG hoặc PNG" : "JPEG or PNG photo"}
        <Input type="file" accept="image/jpeg,image/png" disabled={!!busy} aria-label={`${vi ? "Ảnh của" : "Photo of"} ${name}`} onChange={(event) => {
          const photo = event.currentTarget.files?.[0];
          if (photo) void send(`photo-${item.id}`, `${path}/${item.id}/photo`, { method: "PUT", body: photo }, vi ? "Đã lưu ảnh." : "Photo saved.");
          event.currentTarget.value = "";
        }} /></label>}
      {failed(`photo-${item.id}`) && <p role="alert">{failed(`photo-${item.id}`)}</p>}
      {item.state === "draft" && <div className="directory-more">
        <p>{vi ? `Mở trong 7 ngày, đích ${item.goal} phiếu. Khách thấy mục ngay khi bạn mở.` : `Open for 7 days with a goal of ${item.goal} votes. Customers see the item as soon as you open it.`}</p>
        <WaitButton busy={busy === `open-${item.id}`} disabled={!!busy} error={failed(`open-${item.id}`)} aria-label={`${vi ? "Mở bình chọn" : "Open voting"}: ${name}`}
          onClick={() => void send(`open-${item.id}`, `${path}/${item.id}/open`, { method: "POST" }, vi ? "Đã mở bình chọn." : "Voting is open.")}>{vi ? "Mở bình chọn" : "Open voting"}</WaitButton>
      </div>}
      {(item.state === "open" || item.state === "ended") && <div className="directory-more">
        <ConfirmButton locale={locale} disabled={!!busy} label={vi ? "Đóng, Tori sẽ nhập" : "Close, Tori will stock it"} title={vi ? `Đóng mục ${name}?` : `Close ${name}?`}
          text={vi ? "Khách thấy ngay là Tori sẽ nhập món này. Mục đã đóng thì không mở lại được." : "Customers see at once that Tori will stock this. A closed item cannot be opened again."}
          onConfirm={() => void send(`stocked-${item.id}`, `${path}/${item.id}/close`, { method: "POST", body: JSON.stringify({ outcome: "stocked" }) }, vi ? "Đã đóng mục." : "Item closed.")} />
        {failed(`stocked-${item.id}`) && <p role="alert">{failed(`stocked-${item.id}`)}</p>}
        <details><summary>{vi ? "Đóng vì không nhập được" : "Close because it is not available"}</summary>
          <form onSubmit={(event) => decline(event, item.id)}>
            <label>{vi ? "Lý do tiếng Việt" : "Reason in Vietnamese"}<Input name="reason_vi" required maxLength={500} /></label>
            <label>{vi ? "Lý do tiếng Anh" : "Reason in English"}<Input name="reason_en" required maxLength={500} /></label>
            <WaitButton type="submit" variant="outline" busy={busy === `declined-${item.id}`} disabled={!!busy} error={failed(`declined-${item.id}`)}>{vi ? "Đóng mục" : "Close item"}</WaitButton>
          </form></details>
      </div>}
    </div>;
  }

  return <section className="directory-page launch-page">
    <PageHeader title={vi ? "Bình chọn sản phẩm" : "Product voting"}
      description={vi ? "Mỗi mục mở trong 7 ngày, đích là 10 phiếu. Khách chỉ thấy mục sau khi bạn mở." : "Each item is open for 7 days with a goal of 10 votes. Customers see an item only after you open it."}
      action={!!data?.length && <AddButton directory={directory}>{vi ? "Tạo bản nháp" : "Create draft"}</AddButton>} />
    {error ? <ErrorState title={vi ? "Không tải được danh sách." : "Could not load the list."}
      action={<Button type="button" variant="outline" onClick={() => void reload()}>{vi ? "Thử lại" : "Retry"}</Button>} />
      : !data ? <Loading locale={locale} />
      : !data.length ? create
      : <Directory directory={directory} rows={data.map((item) => ({ ...item, code: item.id }))} heads={vi ? ["Mục", "Số phiếu", "Trạng thái"] : ["Item", "Votes", "Status"]}
        cells={(item) => <>
          <span className="launch-name">{item.photo_url && <img src={item.photo_url} alt="" loading="lazy" />}{item[`name_${locale}`]}</span>
          <span>{item.votes}/{item.goal} {vi ? "phiếu" : "votes"}</span>
          <span className="service-badge" data-active={item.state === "open"}>{voteState(item, locale)}</span>
        </>}
        editor={editor} create={create} empty={null} />}
  </section>;
}
