import { useState, type FormEvent } from "react";
import { Link } from "react-router";
import type { Locale } from "./api";
import { Badge } from "./components/ui/badge";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { NativeSelect, NativeSelectOption } from "./components/ui/native-select";
import { Textarea } from "./components/ui/textarea";
import { ConfirmButton } from "./confirm-button";
import { request, RequestError, useAdminData } from "./staff-request";
import { Loading, WaitButton } from "./states";
import "./discussion.css";

type Topic = "product" | "journal" | "build";
export type Kind = "post" | "review" | "build";
type Post = { id: string; body: string; author: string | null; created_at: string; answer: string | null; mine: boolean; hidden: boolean; reason: string | null };
type Posts = { viewer: "guest" | "unverified" | "customer" | "staff"; items: Post[]; more: boolean };

const focus = (node: HTMLElement | null) => node?.focus();
export const day = (value: string, locale: Locale) => new Intl.DateTimeFormat(locale === "vi" ? "vi-VN" : "en-US", { dateStyle: "medium", timeZone: "Asia/Ho_Chi_Minh" }).format(new Date(value));

export const reasonNames = {
  spam: ["Quảng cáo, spam", "Advertising or spam"],
  abuse: ["Xúc phạm, quấy rối", "Insulting or harassing"],
  personal: ["Lộ thông tin cá nhân", "Shows personal details"],
  misleading: ["Sai sự thật, gây hiểu lầm", "False or misleading"],
  other: ["Lý do khác", "Something else"],
} as const;

/** A new tab, so that what was typed stays in this one. */
const SignIn = ({ children }: { children: string }) => <Link to="/account/login" target="_blank">{children}</Link>;

function Ended({ vi }: { vi: boolean }) {
  return <>{vi ? "Bạn chưa đăng nhập tài khoản khách hàng, hoặc phiên đã hết. " : "You are not signed in with a customer account, or your session has ended. "}
    <SignIn>{vi ? "Đăng nhập ở thẻ mới, rồi gửi lại" : "Sign in in a new tab, then send again"}</SignIn></>;
}

export function ReportButton({ kind, id, of, label, locale }: { kind: Kind; id: string; of: string; label?: string; locale: Locale }) {
  const vi = locale === "vi";
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState<"new" | "before">();
  const [failed, setFailed] = useState<number>();
  // The form stands on the page only once asked for: a list holds many of these.
  const [opened, setOpened] = useState(false);

  async function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setFailed(undefined);
    try {
      await request(`/reports/${kind}/${id}`, { method: "POST", body: JSON.stringify({ reason: form.get("reason"), note: String(form.get("note")).trim() || null }) });
      setSent("new");
    } catch (failure) {
      const status = failure instanceof RequestError ? failure.status : 0;
      if (status === 409) setSent("before");
      else setFailed(status);
    } finally {
      setBusy(false);
    }
  }

  if (sent) return <p role="status" tabIndex={-1} ref={focus}>{sent === "new"
    ? vi ? "Đã gửi báo cáo. Nhân viên sẽ xem." : "Report sent. Staff will look at it."
    : vi ? "Bạn đã báo cáo nội dung này rồi." : "You have already reported this."}</p>;
  return <details className="report" onToggle={(event) => { if (event.currentTarget.open) setOpened(true); }}>
    <summary>{label ?? (vi ? "Báo cáo" : "Report")}<span className="sr-only">: {of}</span></summary>
    {opened && <form onSubmit={(event) => void send(event)}>
      <label>{vi ? "Lý do" : "Reason"}<NativeSelect name="reason" required defaultValue="">
        <NativeSelectOption value="" disabled>{vi ? "Chọn lý do" : "Choose a reason"}</NativeSelectOption>
        {Object.entries(reasonNames).map(([value, [viName, enName]]) => <NativeSelectOption key={value} value={value}>{vi ? viName : enName}</NativeSelectOption>)}
      </NativeSelect></label>
      <label>{vi ? "Ghi chú (không bắt buộc)" : "Note (optional)"}<Input name="note" maxLength={500} autoComplete="off" /></label>
      <WaitButton type="submit" variant="outline" busy={busy}>{vi ? "Gửi báo cáo" : "Send report"}</WaitButton>
      {failed !== undefined && <p role="alert">{failed === 401 ? <Ended vi={vi} />
        : failed === 429 ? vi ? "Bạn đã gửi nhiều báo cáo. Hãy thử lại sau 30 phút." : "You sent many reports. Try again in 30 minutes."
        : failed === 404 ? vi ? "Nội dung này không còn hiện. Hãy tải lại trang." : "This is no longer shown. Reload the page."
        : vi ? "Chưa gửi được. Hãy thử lại." : "Could not send. Try again."}</p>}
    </form>}
  </details>;
}

/** The questions about a product, or the comments under an article or a customer's bike. */
export function Discussion({ topic, id, locale }: { topic: Topic; id: string; locale: Locale }) {
  const vi = locale === "vi";
  const asks = topic === "product";
  const path = `/discussions/${topic}/${encodeURIComponent(id)}`;
  const [limit, setLimit] = useState(10);
  const [asked, setAsked] = useState(0);
  const { data, error } = useAdminData<Posts>(`${path}?limit=${limit}&v=${asked}`);
  // What is shown stays while a longer list loads.
  const [last, setLast] = useState<Posts>();
  if (data && data !== last) setLast(data);
  const shown = data ?? last;
  const [busy, setBusy] = useState("");
  const [said, setSaid] = useState("");
  const [failed, setFailed] = useState<{ at: string; status: number; code?: string }>();

  async function run(at: string, target: string, options: RequestInit, done: string) {
    if (busy) return false;
    setBusy(at);
    setSaid("");
    setFailed(undefined);
    try {
      await request(target, options);
      setSaid(done);
      setAsked((count) => count + 1);
      return true;
    } catch (failure) {
      const known = failure instanceof RequestError ? failure : undefined;
      setFailed({ at, status: known?.status ?? 0, code: known?.code });
      return false;
    } finally {
      setBusy("");
    }
  }

  async function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const values = new FormData(form);
    const body = JSON.stringify({ body: String(values.get("body")).trim(), author: String(values.get("author")).trim() || null });
    if (await run("send", path, { method: "POST", body }, asks ? vi ? "Đã gửi câu hỏi." : "Question sent." : vi ? "Đã đăng bình luận." : "Comment posted.")) form.reset();
  }

  const problem = !failed ? "" : failed.status === 401 ? <Ended vi={vi} />
    : failed.code === "post_limit" ? vi ? "Bạn đã gửi 10 lần trong nửa giờ. Hãy đợi một lúc rồi gửi lại." : "You sent 10 times in half an hour. Wait a while, then send again."
    : failed.code === "email_unverified" ? vi ? "Bạn cần xác minh email trước." : "Verify your email first."
    : failed.status === 404 ? vi ? "Nội dung này không còn hiện. Hãy tải lại trang." : "This is no longer shown. Reload the page."
    : failed.status === 422 ? vi ? "Chưa gửi được. Tên hiển thị không được là email hay số điện thoại." : "Could not send. The name to show cannot be an email address or phone number."
    : failed.at === "send" ? vi ? "Chưa gửi được. Hãy thử lại." : "Could not send. Try again."
    : vi ? "Chưa xóa được. Hãy thử lại." : "Could not delete it. Try again.";

  const title = asks ? vi ? "Hỏi đáp" : "Questions and answers" : vi ? "Bình luận" : "Comments";
  const Heading = topic === "build" ? "h3" : "h2";
  const anyone = vi ? "Khách của Tori" : "Tori customer";
  return <section className="discussion" aria-label={title}>
    <Heading>{title}</Heading>
    {said && <p role="status" tabIndex={-1} ref={focus} className="notice" data-tone="success">{said}</p>}
    {shown?.viewer === "guest" && <p><Link to="/account/login">{asks ? vi ? "Đăng nhập để hỏi cửa hàng" : "Sign in to ask the shop" : vi ? "Đăng nhập để bình luận" : "Sign in to comment"}</Link></p>}
    {shown?.viewer === "unverified" && <p className="notice" data-tone="info">{vi ? "Bạn cần xác minh email trước khi gửi. " : "Verify your email before you send. "}
      <Link to="/account/forgot">{vi ? "Nhận thư đặt lại mật khẩu để xác minh" : "Get a password reset email to verify it"}</Link></p>}
    {shown?.viewer === "customer" && <form onSubmit={(event) => void send(event)}>
      <label>{asks ? vi ? "Câu hỏi của bạn" : "Your question" : vi ? "Bình luận của bạn" : "Your comment"}<Textarea name="body" required maxLength={1000} rows={3} /></label>
      <label>{asks ? vi ? "Tên hiện cùng câu hỏi (không bắt buộc)" : "Name shown with your question (optional)" : vi ? "Tên hiện cùng bình luận (không bắt buộc)" : "Name shown with your comment (optional)"}<Input name="author" maxLength={40} autoComplete="off" /></label>
      <p><small>{vi ? `Ai cũng đọc được. Để trống thì hiện là “${anyone}”. Đừng ghi thông tin cá nhân.` : `Everyone can read it. Leave the name empty to appear as “${anyone}”. Leave out personal details.`}</small></p>
      <WaitButton type="submit" busy={busy === "send"} disabled={!!busy}>{asks ? vi ? "Gửi câu hỏi" : "Send question" : vi ? "Đăng bình luận" : "Post comment"}</WaitButton>
      {failed?.at === "send" && <p role="alert">{problem}</p>}
    </form>}
    {error ? <p role="alert">{vi ? "Không tải được. Hãy tải lại trang." : "Could not load. Reload the page."}</p>
      : !shown ? <Loading locale={locale} rows={2} />
      : !shown.items.length ? <p>{asks ? vi ? "Chưa có câu hỏi nào." : "No questions yet." : vi ? "Chưa có bình luận nào." : "No comments yet."}</p>
      : <ul aria-label={title}>{shown.items.map((post) => <li key={post.id}>
        <div className="discussion-post">
          <p className="discussion-by"><bdi>{post.author ?? anyone}</bdi> · <time dateTime={post.created_at}>{day(post.created_at, locale)}</time></p>
          <p className="discussion-text" dir="auto">{post.body}</p>
          {post.answer ? <div className="discussion-answer">
            <Badge variant="secondary">{vi ? "Tori trả lời" : "Answer from Tori"}</Badge>
            <p className="discussion-text" dir="auto">{post.answer}</p>
          </div> : asks && !post.hidden && <p><small>{vi ? "Đang chờ Tori trả lời." : "Waiting for Tori to answer."}</small></p>}
          {post.hidden && <p className="notice" data-tone="info">{vi ? "Cửa hàng đã ẩn nội dung này, chỉ bạn còn thấy. Lý do: " : "The shop has hidden this; only you still see it. Reason: "}{post.reason}</p>}
          {post.mine ? <ConfirmButton locale={locale} disabled={!!busy} label={vi ? "Xóa" : "Delete"} of={post.body.slice(0, 40)}
            title={asks ? vi ? "Xóa câu hỏi của bạn?" : "Delete your question?" : vi ? "Xóa bình luận của bạn?" : "Delete your comment?"}
            text={asks ? vi ? "Câu hỏi và câu trả lời sẽ bị xóa hẳn." : "The question and its answer are erased." : vi ? "Bình luận sẽ bị xóa hẳn." : "The comment is erased."}
            onConfirm={() => void run(post.id, `/discussions/posts/${post.id}`, { method: "DELETE" }, vi ? "Đã xóa." : "Deleted.")} />
            : <ReportButton kind="post" id={post.id} of={post.body.slice(0, 40)} locale={locale} />}
          {failed?.at === post.id && <p role="alert">{problem}</p>}
        </div>
      </li>)}</ul>}
    {shown?.more && limit < 500 && <Button type="button" variant="outline" disabled={!data} onClick={() => setLimit(limit + 10)}>{vi ? "Xem thêm" : "Show more"}</Button>}
  </section>;
}
