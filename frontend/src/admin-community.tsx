import { useState, type FormEvent } from "react";
import { Link } from "react-router";
import type { Locale } from "./api";
import { Badge } from "./components/ui/badge";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { Textarea } from "./components/ui/textarea";
import { day, reasonNames, type Kind } from "./discussion";
import { request, RequestError, useAdminData } from "./staff-request";
import { saved } from "./staff-saved";
import { ErrorState, Loading, Nothing, PageHeader, useNavCount, WaitButton } from "./states";
import "./admin-community.css";

type Both = { vi: string; en: string };
type Question = { id: string; body: string; author: string | null; created_at: string; answer: string | null; hidden: boolean; product: Both; link: string };
type Reported = { kind: Kind; id: string; where: Both; link: string; author: string | null; text: string; hidden: boolean; open: boolean; decision: string | null; reports: { reason: keyof typeof reasonNames; note: string | null }[]; allowed: boolean };
type Community = { questions: Question[]; reports: Reported[] };
type Save = (key: string, path: string, method: string, body: object, done: string) => void;
type Shared = { locale: Locale; busy: string; problem: (key: string) => string | undefined; save: Save };

const words = (event: FormEvent<HTMLFormElement>, name: string) => String(new FormData(event.currentTarget).get(name)).trim();

/** Hides or restores one thing, or keeps it as it is, always with a reason. */
function Decide({ locale, busy, problem, save, kind, id, hidden, to, label, of }: Shared & { kind: Kind; id: string; hidden: boolean; to: boolean; label: string; of: string }) {
  const vi = locale === "vi";
  const key = `${kind}:${id}:${to}`;
  return <details>
    <summary>{label}<span className="sr-only">: {of}</span></summary>
    <form className="community-form" onSubmit={(event) => {
      event.preventDefault();
      save(key, `/staff/content/${kind}/${id}`, "PATCH", { hidden: to, was_hidden: hidden, reason: words(event, "reason") }, vi ? "Đã lưu quyết định." : "Decision saved.");
    }}>
      <label>{vi ? "Lý do" : "Reason"}<Input name="reason" required maxLength={500} autoComplete="off" /></label>
      <WaitButton type="submit" variant="outline" busy={busy === key} disabled={!!busy} error={problem(key)}>{label}</WaitButton>
    </form>
  </details>;
}

function QuestionCard({ row, ...shared }: Shared & { row: Question }) {
  const { locale, busy, problem, save } = shared;
  const vi = locale === "vi";
  const key = `answer:${row.id}`;
  const of = row.body.slice(0, 40);
  const form = <form className="community-form" onSubmit={(event) => {
    event.preventDefault();
    save(key, `/staff/questions/${row.id}/answer`, "PUT", { answer: words(event, "answer"), before: row.answer }, vi ? "Đã lưu câu trả lời." : "Answer saved.");
  }}>
    <label>{vi ? "Câu trả lời" : "Answer"}<Textarea name="answer" required maxLength={2000} rows={3} defaultValue={row.answer ?? ""} /></label>
    <WaitButton type="submit" busy={busy === key} disabled={!!busy} error={problem(key)}>{vi ? "Gửi câu trả lời" : "Send answer"}</WaitButton>
  </form>;
  return <li className="card">
    <Link to={row.link}>{row.product[locale]}</Link>
    <small><bdi>{row.author ?? (vi ? "Khách của Tori" : "Tori customer")}</bdi> · {day(row.created_at, locale)}</small>
    <p className="discussion-text" dir="auto">{row.body}</p>
    {row.hidden && <p><Badge variant="secondary">{vi ? "Đang ẩn" : "Hidden"}</Badge></p>}
    {row.answer === null ? form : <>
      <p className="discussion-text"><strong>{vi ? "Đã trả lời: " : "Answered: "}</strong>{row.answer}</p>
      <details><summary>{vi ? "Sửa câu trả lời" : "Change the answer"}<span className="sr-only">: {of}</span></summary>{form}</details>
    </>}
    <Decide {...shared} kind="post" id={row.id} hidden={row.hidden} to={!row.hidden} of={of} label={row.hidden ? vi ? "Hiện lại câu hỏi" : "Restore the question" : vi ? "Ẩn câu hỏi" : "Hide the question"} />
  </li>;
}

const kindNames = { post: ["Câu hỏi hoặc bình luận", "Question or comment"], review: ["Đánh giá", "Review"], build: ["Xe của khách", "Customer build"] } as const;

function ReportCard({ row, ...shared }: Shared & { row: Reported }) {
  const vi = shared.locale === "vi";
  const at = vi ? 0 : 1;
  const of = row.text.slice(0, 40);
  const target = { kind: row.kind, id: row.id, hidden: row.hidden, of };
  return <li className="card">
    <span className="eyebrow">{kindNames[row.kind][at]} · {row.open ? vi ? "Chờ quyết định" : "Waiting" : vi ? "Đã quyết định" : "Decided"}</span>
    <Link to={row.link}>{row.where[shared.locale]}</Link>
    <small><bdi>{row.author ?? (vi ? "Không ghi tên" : "No name")}</bdi></small>
    <p className="discussion-text" dir="auto">{row.text}</p>
    {row.hidden && <p><Badge variant="secondary">{vi ? "Đang ẩn" : "Hidden"}</Badge></p>}
    <ul aria-label={vi ? "Các báo cáo" : "Reports"}>{row.reports.map((one, index) => <li key={index}>{reasonNames[one.reason][at]}{one.note && `: ${one.note}`}</li>)}</ul>
    {row.decision && <p>{vi ? "Lý do quyết định gần nhất: " : "Reason of the last decision: "}{row.decision}</p>}
    {!row.allowed ? <p>{vi ? "Chỉ quản trị viên quyết định về đánh giá." : "Only an administrator decides on reviews."}</p> : <>
      {!row.hidden && <Decide {...shared} {...target} to={true} label={vi ? "Ẩn nội dung" : "Hide it"} />}
      {row.hidden && (row.kind !== "build" || row.open ? <Decide {...shared} {...target} to={false} label={vi ? "Hiện lại" : "Restore it"} />
        : <Link to="/admin/builds">{vi ? "Duyệt lại ở trang Xe của khách" : "Approve it again under Customer builds"}</Link>)}
      {row.open && <Decide {...shared} {...target} to={row.hidden} label={row.hidden ? vi ? "Vẫn ẩn" : "Keep it hidden" : vi ? "Giữ lại" : "Keep it"} />}
    </>}
  </li>;
}

export function AdminCommunity({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const [asked, setAsked] = useState(0);
  const { data, error } = useAdminData<Community>(`/staff/community?v=${asked}`);
  const [busy, setBusy] = useState("");
  const [failed, setFailed] = useState<{ key: string; status: number }>();
  const waiting = data?.questions.filter((row) => row.answer === null && !row.hidden) ?? [];
  const others = data?.questions.filter((row) => !waiting.includes(row)) ?? [];
  useNavCount("community", data && waiting.length + data.reports.filter((row) => row.open).length);

  const save: Save = async (key, path, method, body, done) => {
    if (busy) return;
    setBusy(key);
    setFailed(undefined);
    try {
      await request(path, { method, body: JSON.stringify(body) });
      saved(done);
      setAsked((count) => count + 1);
    } catch (failure) {
      setFailed({ key, status: failure instanceof RequestError ? failure.status : 0 });
    } finally {
      setBusy("");
    }
  };
  const problem = (key: string) => failed?.key !== key ? undefined
    : failed.status === 409 ? vi ? "Chưa lưu được. Nội dung vừa được người khác thay đổi, hãy tải lại trang." : "Could not save. Someone else just changed this, so reload the page."
    : failed.status === 404 ? vi ? "Chưa lưu được. Người viết có thể đã xóa, hãy tải lại trang." : "Could not save. The author may have removed it, so reload the page."
    : failed.status === 401 || failed.status === 403 ? vi ? "Chưa lưu được. Phiên có thể đã hết: đăng nhập lại ở thẻ mới, rồi gửi lại." : "Could not save. Your session may have ended: sign in again in a new tab, then send again."
    : vi ? "Chưa lưu được. Hãy thử lại." : "Could not save. Try again.";
  const shared = { locale, busy, problem, save };
  // A changed row starts with an empty form again.
  const questionKey = (row: Question) => `${row.id}:${row.answer}:${row.hidden}`;

  return <section className="staff-list community-page">
    <PageHeader title={vi ? "Hỏi đáp và báo cáo" : "Questions and reports"} />
    {error ? <ErrorState title={vi ? "Không tải được nội dung." : "Could not load content."}
      action={<Button type="button" variant="outline" onClick={() => setAsked((count) => count + 1)}>{vi ? "Thử lại" : "Retry"}</Button>} /> : !data ? <Loading locale={locale} /> : <>
      {!waiting.length && !data.reports.length ? <Nothing next={vi ? "Câu hỏi từ trang sản phẩm và nội dung khách báo cáo hiện ở đây." : "Questions from product pages and content that customers report appear here."}>{vi ? "Không có câu hỏi hoặc báo cáo đang chờ." : "No pending questions or reports."}</Nothing>
        : <div className="community-queues">
          <div>
            <h2>{vi ? "Câu hỏi chờ trả lời" : "Questions waiting for an answer"}</h2>
            {!waiting.length ? <p>{vi ? "Không còn câu hỏi nào chờ." : "No questions are waiting."}</p>
              : <ul className="community" aria-label={vi ? "Câu hỏi chờ trả lời" : "Questions waiting for an answer"}>{waiting.map((row) => <QuestionCard key={questionKey(row)} row={row} {...shared} />)}</ul>}
          </div>
          <div>
            <h2>{vi ? "Nội dung bị báo cáo" : "Reported content"}</h2>
            {!data.reports.length ? <p>{vi ? "Chưa có báo cáo nào." : "No reports yet."}</p>
              : <ul className="community" aria-label={vi ? "Nội dung bị báo cáo" : "Reported content"}>{data.reports.map((row) => <ReportCard key={`${row.id}:${row.open}:${row.hidden}`} row={row} {...shared} />)}</ul>}
          </div>
        </div>}
      {!!others.length && <>
        <h2>{vi ? "Câu hỏi khác" : "Other questions"}</h2>
        <ul className="community" aria-label={vi ? "Câu hỏi khác" : "Other questions"}>{others.map((row) => <QuestionCard key={questionKey(row)} row={row} {...shared} />)}</ul>
      </>}
    </>}
  </section>;
}
