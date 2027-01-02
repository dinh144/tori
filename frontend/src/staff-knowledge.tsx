import { useState, type FormEvent } from "react";
import type { Locale } from "./api";
import { Badge } from "./components/ui/badge";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { NativeSelect, NativeSelectOption } from "./components/ui/native-select";
import { Textarea } from "./components/ui/textarea";
import { request, RequestError, useAdminData } from "./staff-request";
import { ErrorState, Loading, Nothing, PageHeader } from "./states";
import "./staff-knowledge.css";

type Gap = { id: number; question: string; before: string | null; answer: string; reason: string; at: string; closest: string | null };
type Summary = { key: string; title_vi: string; published: boolean };
type Answer = Summary & { body_vi: string; title_en: string; body_en: string; revision: number; questions: string[] };

const root = "/admin/knowledge";
const copy = {
  vi: {
    title: "Dạy trợ lý", intro: "Nối câu khách hỏi với câu trả lời của cửa hàng.", failed: "Chưa hoàn tất. Tải lại trang rồi thử lại.",
    gaps: "Câu cần xem lại", none: "Không còn câu hỏi chờ xử lý.",
    gapsHelp: "Trợ lý chưa trả lời tốt những câu này. Chỉ cho nó một lần, những câu gần giống sẽ được trả lời đúng ngay.",
    limits: "Số điện thoại, email và địa chỉ đã được lọc, nhưng tên người có thể còn sót. Câu của khách tự xóa sau 90 ngày, nên hãy viết lại bằng lời của bạn.",
    gapsFailed: "Không tải được câu hỏi.", answersFailed: "Không tải được câu trả lời.", retry: "Thử lại", open: "Trả lời câu này", live: "Đang dùng",
    noMatch: "Không có câu trả lời phù hợp.", noAnswers: "Chưa có câu trả lời nào.", reads: "Trợ lý tự đọc những gì?",
    reasons: { unknown: "Cửa hàng chưa có thông tin này", handover: "Đã chuyển cho nhân viên", unhelpful: "Khách báo chưa hữu ích", fallback: "Trợ lý không trả lời được" } as Record<string, string>,
    before: "Trước đó khách hỏi: ", said: "Trợ lý đáp: ", means: "Câu này hỏi về", choose: "Chọn một câu trả lời", own: "Viết lại câu hỏi bằng lời của bạn", ownHelp: "Không ghi tên hay thông tin riêng của khách.", teach: "Dạy trợ lý", drop: "Bỏ qua",
    write: "Chưa có câu nào hợp, viết câu trả lời mới",
    answers: "Câu trả lời của cửa hàng", search: "Tìm câu trả lời", add: "Thêm câu trả lời",
    answersHelp: "Giá, tồn kho, thông số, cỡ xe và phí giao trợ lý tự đọc từ dữ liệu. Quy định, dịch vụ và lời khuyên thì nó chỉ nói theo các câu đang dùng ở đây.",
    draft: "Bản nháp", name: "Tên câu trả lời", body: "Câu trả lời", nameEn: "Tên tiếng Anh", bodyEn: "Câu trả lời tiếng Anh",
    english: "Bỏ trống thì khách hỏi tiếng Anh nhận ý của câu tiếng Việt.",
    questions: "Khách hay hỏi thế nào", lines: "Mỗi dòng một câu, viết như khách nhắn. Càng nhiều cách nói, trợ lý tìm càng đúng.",
    save: "Lưu thay đổi", publish: "Cho trợ lý dùng", stop: "Ngừng dùng", keep: "Lưu nháp", saved: "Đã lưu.",
    waiting: "Đã lưu nháp. Câu hỏi của khách vẫn chờ tới khi trợ lý được dùng câu trả lời.",
    conflict: "Có người vừa sửa câu này. Tải lại trang rồi sửa tiếp.",
    own_words: "Có chỗ lặp lại câu của khách. Hãy viết tên, câu trả lời và câu hỏi bằng lời của bạn.",
    older: "Xem câu cũ hơn", newest: "Về câu mới nhất",
    dropAll: (count: number) => `Bỏ qua cả ${count} câu đang hiện`, dropHelp: "Các câu này rời danh sách và không lấy lại được. Hãy dạy trợ lý những câu cần giữ trước.",
    answer_not_published: "Trợ lý chưa được dùng câu trả lời này. Hãy cho trợ lý dùng trước, rồi tải lại trang và nối câu hỏi.",
  },
  en: {
    title: "Teach the assistant", intro: "Connect what visitors ask with an answer of the shop.", failed: "Not completed. Reload the page and try again.",
    gaps: "Questions to review", none: "No questions waiting.",
    gapsHelp: "The assistant did not answer these well. Show it once, and questions like them are answered right away.",
    limits: "Phone numbers, email and street addresses are filtered out, but a name can slip through. A visitor's words delete themselves after 90 days, so write in your own words.",
    gapsFailed: "Could not load the questions.", answersFailed: "Could not load the answers.", retry: "Retry", open: "Answer this question", live: "In use",
    noMatch: "No matching answers.", noAnswers: "No answers yet.", reads: "What does the assistant read by itself?",
    reasons: { unknown: "The shop has not written this down", handover: "Sent to staff", unhelpful: "Marked not helpful", fallback: "The assistant had no answer" } as Record<string, string>,
    before: "Asked before that: ", said: "The assistant said: ", means: "This question is about", choose: "Choose an answer", own: "Ask it in your own words", ownHelp: "Leave out names and private details of the visitor.", teach: "Teach the assistant", drop: "Dismiss",
    write: "Nothing fits, so write a new answer",
    answers: "Answers of the shop", search: "Search the answers", add: "Add an answer",
    answersHelp: "The assistant reads prices, stock, specifications, sizes and delivery fees from the data. For rules, services and advice it only says what is in use here.",
    draft: "Draft", name: "Name of the answer", body: "Answer", nameEn: "Name in English", bodyEn: "Answer in English",
    english: "Without these, visitors who write in English get the sense of the Vietnamese answer.",
    questions: "How visitors ask", lines: "One question a line, in the words of visitors. The more ways of asking, the better the assistant finds it.",
    save: "Save changes", publish: "Let the assistant use it", stop: "Stop using", keep: "Save draft", saved: "Saved.",
    waiting: "Draft saved. The visitor's question waits until the assistant may use the answer.",
    conflict: "Someone has just changed this answer. Reload the page before you go on.",
    own_words: "Some of this repeats a visitor's words. Write the name, the answer and the questions in your own words.",
    older: "Show older questions", newest: "Back to the newest",
    dropAll: (count: number) => `Dismiss all ${count} questions shown`, dropHelp: "They leave the list and cannot be brought back. Teach the assistant the ones you need first.",
    answer_not_published: "The assistant may not use this answer yet. Let it use the answer first, then reload the page and link the question.",
  },
};

const plain = (words: string) => words.normalize("NFD").replace(/\p{M}/gu, "").replace(/đ/gi, "d").toLowerCase();

function keyOf(title: string, used: string[]) {
  const base = plain(title).replace(/[^a-z0-9]+/g, "-").slice(0, 50).replace(/^-+|-+$/g, "") || "answer";
  let key = base;
  for (let number = 2; used.includes(key); number++) key = `${base}-${number}`;
  return key;
}

type Problem = "conflict" | "failed" | "own_words" | "answer_not_published";

function problem(error: unknown): Problem {
  if (!(error instanceof RequestError)) return "failed";
  if (error.code === "own_words" || error.code === "answer_not_published") return error.code;
  return error.status === 409 ? "conflict" : "failed";
}

/** One answer to write or to change. gap: the question it is written for. */
function AnswerForm({ locale, answer, used, gap, onSaved }: {
  locale: Locale; answer?: Answer; used: string[]; gap?: number; onSaved: (saved: Answer) => void;
}) {
  const text = copy[locale];
  const [status, setStatus] = useState<"" | "saving" | "saved" | "waiting" | Problem>("");

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const fields = new FormData(form);
    const field = (name: string) => String(fields.get(name) ?? "").trim();
    const button = (event.nativeEvent as SubmitEvent).submitter as HTMLButtonElement | null;
    const questions = field("questions").split("\n").map((line) => line.trim()).filter(Boolean);
    const published = button?.value === "publish";
    setStatus("saving");
    try {
      const saved = await request<Answer>(`${root}/answers/${answer?.key ?? keyOf(field("title_vi"), used)}`, {
        method: "PUT",
        body: JSON.stringify({
          title_vi: field("title_vi"), body_vi: field("body_vi"), title_en: field("title_en"), body_en: field("body_en"),
          questions, removed: answer?.questions.filter((line) => !questions.includes(line)) ?? [],
          // A draft answers nobody, so the question stays in the list.
          published, revision: answer?.revision ?? 0, gaps: gap === undefined || !published ? [] : [gap],
        }),
      });
      setStatus(gap === undefined || published ? "saved" : "waiting");
      if (!answer) form.reset();
      onSaved(saved);
    } catch (error) {
      setStatus(problem(error));
    }
  }

  const live = !!answer?.published;
  const publish = <Button type="submit" value="publish">{live ? text.save : text.publish}</Button>;
  const draft = <Button type="submit" value="draft" variant="outline">{live ? text.stop : text.keep}</Button>;
  return <form className="knowledge-form" onSubmit={(event) => void save(event)}>
    <fieldset disabled={status === "saving"}>
      <label>{text.name}<Input name="title_vi" required maxLength={200} defaultValue={answer?.title_vi} /></label>
      <label>{text.body}<Textarea name="body_vi" required maxLength={2000} rows={4} defaultValue={answer?.body_vi} /></label>
      <label>{text.questions}<Textarea name="questions" required={gap !== undefined} rows={4} defaultValue={answer?.questions.join("\n")} /></label>
      <small>{text.lines} {text.ownHelp}</small>
      <label>{text.nameEn}<Input name="title_en" maxLength={200} defaultValue={answer?.title_en} /></label>
      <label>{text.bodyEn}<Textarea name="body_en" maxLength={2000} rows={3} defaultValue={answer?.body_en} /></label>
      <small>{text.english}</small>
      {/* Enter presses the first button, which therefore leaves a draft a draft. */}
      <div className="toolbar">{live ? <>{publish}{draft}</> : <>{draft}{publish}</>}</div>
      {(status === "saved" || status === "waiting") && <p role="status">{text[status]}</p>}
      {status !== "" && status !== "saving" && status !== "saved" && status !== "waiting" && <p role="alert">{text[status]}</p>}
    </fieldset>
  </form>;
}

/** An answer in the list. It is loaded when somebody opens it. */
function Entry({ locale, summary, used, onSaved }: { locale: Locale; summary: Summary; used: string[]; onSaved: (saved: Answer) => void }) {
  const text = copy[locale];
  const [open, setOpen] = useState(false);
  const { data, error, setData } = useAdminData<Answer>(open ? `${root}/answers/${summary.key}` : null);
  return <details onToggle={(event) => setOpen(event.currentTarget.open)}>
    <summary><span>{summary.title_vi}</span> <Badge variant={summary.published ? "secondary" : "warning"}>{summary.published ? text.live : text.draft}</Badge></summary>
    {data ? <AnswerForm locale={locale} answer={data} used={used} onSaved={(saved) => { setData(saved); onSaved(saved); }} />
      : error ? <p role="alert">{text.failed}</p> : <Loading locale={locale} rows={2} />}
  </details>;
}

/** What visitors got no good answer to, and everything the shop has told the assistant. */
export function StaffKnowledge({ locale }: { locale: Locale }) {
  const text = copy[locale];
  const [before, setBefore] = useState<number>();
  const [version, setVersion] = useState(0);
  const gaps = useAdminData<Gap[]>(`${root}/gaps?${before ? `before=${before}&` : ""}v=${version}`);
  const [answersVersion, setAnswersVersion] = useState(0);
  const answers = useAdminData<Summary[]>(`${root}/answers${answersVersion ? `?v=${answersVersion}` : ""}`);
  const [sending, setSending] = useState(false);
  const busy = sending || gaps.refreshing;
  const [failed, setFailed] = useState<{ id?: number; why: Problem }>();
  const [wanted, setWanted] = useState("");
  const all = answers.data ?? [];
  const used = all.map(({ key }) => key);
  const found = all.filter(({ title_vi }) => plain(wanted).split(/\s+/).every((word) => plain(title_vi).includes(word)));

  // Older questions move up when some leave the page.
  const done = () => setVersion(version + 1);
  const saved = ({ key, title_vi, published }: Answer) => answers.setData([...all.filter((one) => one.key !== key), { key, title_vi, published }]
    .sort((left, right) => left.title_vi.localeCompare(right.title_vi, "vi")));

  /** id: the question it is about, or none when it is about all that are shown. */
  async function send(body: object, id?: number) {
    setSending(true);
    setFailed(undefined);
    try {
      await request(`${root}/gaps${id === undefined ? "" : `/${id}`}`, { method: "POST", body: JSON.stringify(body) });
      done();
    } catch (error) {
      setFailed({ id, why: problem(error) });
    } finally {
      setSending(false);
    }
  }

  const retry = (title: string, again: () => void) => <ErrorState title={title} action={<Button variant="outline" onClick={again}>{text.retry}</Button>} />;

  return <div className="knowledge-page">
    <PageHeader title={text.title} description={text.intro} />
    <div className="knowledge-columns" data-waiting={!!gaps.data?.length || undefined}>
      <section aria-labelledby="gaps">
        <h2 id="gaps">{text.gaps}</h2>
        {gaps.error ? retry(text.gapsFailed, done) : !gaps.data ? <Loading locale={locale} rows={2} />
          : gaps.data.length > 0 ? <p className="knowledge-note">{text.gapsHelp}</p>
          : !before && <p>{text.none}</p>}
        {answers.data && gaps.data?.map((gap, index) => <article key={gap.id} className="admin-panel">
          <h3>{gap.question}</h3>
          <p className="knowledge-note">{text.reasons[gap.reason] ?? gap.reason}, {new Date(gap.at).toLocaleString(locale, { timeZone: "Asia/Ho_Chi_Minh", dateStyle: "short", timeStyle: "short" })}</p>
          <details open={index === 0}><summary>{text.open}</summary>
            {(gap.before || gap.answer) && <blockquote>
              {gap.before && <p>{text.before}{gap.before}</p>}
              {gap.answer && <p>{text.said}{gap.answer}</p>}
            </blockquote>}
            <p className="knowledge-note" id={`own-${gap.id}`}>{text.limits}</p>
            <form className="knowledge-link" onSubmit={(event) => {
              event.preventDefault();
              const fields = new FormData(event.currentTarget);
              void send({ answer: String(fields.get("answer")), question: String(fields.get("question")) }, gap.id);
            }}>
              <label>{text.means}<NativeSelect name="answer" required defaultValue={gap.closest ?? ""}>
                <NativeSelectOption value="" disabled>{text.choose}</NativeSelectOption>
                {all.filter(({ published }) => published).map(({ key, title_vi }) => <NativeSelectOption key={key} value={key}>{title_vi}</NativeSelectOption>)}
              </NativeSelect></label>
              <label>{text.own}<Input name="question" required maxLength={640} aria-describedby={`own-${gap.id}`} /></label>
              <div className="toolbar">
                <Button type="submit" disabled={busy}>{text.teach}</Button>
                <Button type="button" variant="outline" disabled={busy} onClick={() => void send({}, gap.id)}>{text.drop}</Button>
              </div>
            </form>
            {failed?.id === gap.id && <p role="alert">{text[failed.why]}</p>}
            <details><summary>{text.write}</summary>
              <AnswerForm locale={locale} used={used} gap={gap.id} onSaved={(answer) => { saved(answer); if (answer.published) done(); }} />
            </details>
          </details>
        </article>)}
        {gaps.data && (before || gaps.data.length === 50) && <div className="toolbar">
          {before && <Button variant="outline" onClick={() => setBefore(undefined)}>{text.newest}</Button>}
          {gaps.data.length === 50 && <Button variant="outline" onClick={() => setBefore(gaps.data!.at(-1)!.id)}>{text.older}</Button>}
        </div>}
        {gaps.data && gaps.data.length > 1 && <details key={`${before}-${version}`}><summary>{text.dropAll(gaps.data.length)}</summary>
          <p>{text.dropHelp}</p>
          <Button variant="outline" disabled={busy} onClick={() => void send({ dismiss: gaps.data!.map(({ id }) => id) })}>{text.drop}</Button>
          {failed && failed.id === undefined && <p role="alert">{text[failed.why]}</p>}
        </details>}
      </section>

      <section aria-labelledby="answers">
        <h2 id="answers">{text.answers}</h2>
        {answers.error ? retry(text.answersFailed, () => setAnswersVersion(answersVersion + 1)) : !answers.data ? <Loading locale={locale} /> : <>
          <Input type="search" aria-label={text.search} placeholder={text.search} value={wanted} onChange={(event) => setWanted(event.target.value)} />
          <details className="knowledge-rows"><summary>{text.add}</summary><AnswerForm locale={locale} used={used} onSaved={saved} /></details>
          {found.length > 0 ? <div className="knowledge-rows">{found.map((one) => <Entry key={one.key} locale={locale} summary={one} used={used} onSaved={saved} />)}</div>
            : <Nothing>{all.length ? text.noMatch : text.noAnswers}</Nothing>}
        </>}
        <details><summary>{text.reads}</summary><p>{text.answersHelp}</p></details>
      </section>
    </div>
  </div>;
}
