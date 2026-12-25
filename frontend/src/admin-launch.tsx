import { useState, type FormEvent } from "react";
import type { Locale } from "./api";
import { ConfirmButton } from "./confirm-button";
import { Input } from "./components/ui/input";
import { Textarea } from "./components/ui/textarea";
import { VoteCount, VotePhoto, voteState, type VoteItem } from "./launch-votes";
import { request, RequestError, useAdminData } from "./staff-request";
import { saved } from "./staff-saved";
import { Loading, Nothing, WaitButton } from "./states";

const path = "/admin/launch/items";

export function AdminLaunch({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const { data, error, setData } = useAdminData<VoteItem[]>(path);
  const [busy, setBusy] = useState("");
  const [problem, setProblem] = useState<{ key: string; text: string }>();
  const failed = (key: string) => problem?.key === key ? problem.text : undefined;

  async function send(key: string, address: string, options: RequestInit, done: string): Promise<boolean> {
    if (!data || busy) return false;
    setBusy(key);
    setProblem(undefined);
    try {
      const item = await request<VoteItem>(address, options);
      setData(data.some(({ id }) => id === item.id) ? data.map((one) => one.id === item.id ? item : one) : [item, ...data]);
      saved(done);
      return true;
    } catch (failure) {
      const status = failure instanceof RequestError ? failure.status : 0;
      setProblem({ key, text: status === 409 ? vi ? "Mục này đã thay đổi. Hãy tải lại trang." : "This item changed. Reload the page."
        : status === 413 ? vi ? "Ảnh vượt quá 8 MB." : "The photo is larger than 8 MB."
        : status === 415 || status === 422 ? vi ? "Chưa lưu: hãy kiểm tra nội dung hoặc dùng ảnh JPEG, PNG." : "Not saved: check the text, or use a JPEG or PNG photo."
        : vi ? "Chưa lưu được. Hãy thử lại." : "Could not save. Try again." });
      return false;
    } finally {
      setBusy("");
    }
  }

  const values = (form: HTMLFormElement) => Object.fromEntries([...new FormData(form)].map(([name, value]) => [name, String(value).trim()]));

  async function add(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    if (await send("add", path, { method: "POST", body: JSON.stringify(values(form)) }, vi ? "Đã thêm mục." : "Item added.")) form.reset();
  }

  function decline(event: FormEvent<HTMLFormElement>, id: string) {
    event.preventDefault();
    void send(`declined-${id}`, `${path}/${id}/close`, { method: "POST", body: JSON.stringify({ outcome: "declined", ...values(event.currentTarget) }) }, vi ? "Đã đóng mục." : "Item closed.");
  }

  return <section className="staff-list">
    <h1>{vi ? "Bình chọn" : "Voting"}</h1>
    <p>{vi ? "Mỗi mục mở trong 7 ngày, đích là 10 phiếu. Khách chỉ thấy mục sau khi bạn mở." : "Each item is open for 7 days with a goal of 10 votes. Customers see an item only after you open it."}</p>
    {error ? <p role="alert">{vi ? "Không tải được danh sách." : "Could not load the list."}</p> : !data ? <Loading locale={locale} /> : <>
      <form className="admin-panel" onSubmit={(event) => void add(event)}>
        <h2>{vi ? "Thêm mục" : "Add an item"}</h2>
        <label>{vi ? "Tên tiếng Việt" : "Name in Vietnamese"}<Input name="name_vi" required maxLength={120} /></label>
        <label>{vi ? "Tên tiếng Anh" : "Name in English"}<Input name="name_en" required maxLength={120} /></label>
        <label>{vi ? "Giới thiệu tiếng Việt" : "Introduction in Vietnamese"}<Textarea name="intro_vi" required maxLength={500} rows={2} /></label>
        <label>{vi ? "Giới thiệu tiếng Anh" : "Introduction in English"}<Textarea name="intro_en" required maxLength={500} rows={2} /></label>
        <WaitButton type="submit" busy={busy === "add"} disabled={!!busy} error={failed("add")}>{vi ? "Thêm bản nháp" : "Add draft"}</WaitButton>
      </form>
      {!data.length ? <Nothing next={vi ? "Thêm mục đầu tiên ở biểu mẫu trên." : "Add the first one in the form above."}>{vi ? "Chưa có mục nào." : "No items yet."}</Nothing>
        : <ul className="catalogue cards" aria-label={vi ? "Các mục bình chọn" : "Voting items"}>{data.map((item) => {
          const name = item[`name_${locale}`];
          return <li className="card" key={item.id}>
            <VotePhoto item={item} locale={locale} />
            <span className="eyebrow">{voteState(item, locale)}</span>
            <h2>{name}</h2>
            <VoteCount item={item} locale={locale} />
            {item.state === "declined" && <p>{vi ? "Lý do: " : "Reason: "}{item[`reason_${locale}`]}</p>}
            {!["stocked", "declined"].includes(item.state) && <label>{vi ? "Ảnh JPEG hoặc PNG" : "JPEG or PNG photo"}
              <Input type="file" accept="image/jpeg,image/png" disabled={!!busy} aria-label={`${vi ? "Ảnh của" : "Photo of"} ${name}`} onChange={(event) => {
                const photo = event.currentTarget.files?.[0];
                if (photo) void send(`photo-${item.id}`, `${path}/${item.id}/photo`, { method: "PUT", body: photo }, vi ? "Đã lưu ảnh." : "Photo saved.");
                event.currentTarget.value = "";
              }} /></label>}
            {failed(`photo-${item.id}`) && <p role="alert">{failed(`photo-${item.id}`)}</p>}
            {item.state === "draft" && <WaitButton busy={busy === `open-${item.id}`} disabled={!!busy} error={failed(`open-${item.id}`)} aria-label={`${vi ? "Mở bình chọn" : "Open voting"}: ${name}`}
              onClick={() => void send(`open-${item.id}`, `${path}/${item.id}/open`, { method: "POST" }, vi ? "Đã mở bình chọn." : "Voting is open.")}>{vi ? "Mở bình chọn" : "Open voting"}</WaitButton>}
            {(item.state === "open" || item.state === "ended") && <>
              <ConfirmButton locale={locale} disabled={!!busy} label={vi ? "Đóng, Tori sẽ nhập" : "Close, Tori will stock it"} title={vi ? `Đóng mục ${name}?` : `Close ${name}?`}
                text={vi ? "Khách thấy ngay là Tori sẽ nhập món này. Mục đã đóng thì không mở lại được." : "Customers see at once that Tori will stock this. A closed item cannot be opened again."}
                onConfirm={() => void send(`stocked-${item.id}`, `${path}/${item.id}/close`, { method: "POST", body: JSON.stringify({ outcome: "stocked" }) }, vi ? "Đã đóng mục." : "Item closed.")} />
              {failed(`stocked-${item.id}`) && <p role="alert">{failed(`stocked-${item.id}`)}</p>}
              <details><summary>{vi ? "Đóng vì không nhập được" : "Close because it is not available"}</summary>
                <form className="staff-actions" onSubmit={(event) => decline(event, item.id)}>
                  <label>{vi ? "Lý do tiếng Việt" : "Reason in Vietnamese"}<Input name="reason_vi" required maxLength={500} /></label>
                  <label>{vi ? "Lý do tiếng Anh" : "Reason in English"}<Input name="reason_en" required maxLength={500} /></label>
                  <WaitButton type="submit" variant="outline" busy={busy === `declined-${item.id}`} disabled={!!busy} error={failed(`declined-${item.id}`)}>{vi ? "Đóng mục" : "Close item"}</WaitButton>
                </form></details>
            </>}
          </li>;
        })}</ul>}
    </>}
  </section>;
}
