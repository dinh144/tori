import { useState, type FormEvent } from "react";
import type { Locale } from "./api";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { NativeSelect, NativeSelectOption } from "./components/ui/native-select";
import { Textarea } from "./components/ui/textarea";
import { request, RequestError, useAdminData } from "./staff-request";

type Gap = { id: number; question: string; before: string | null; answer: string; reason: string; at: string; closest: string | null };
type Summary = { key: string; title_vi: string; published: boolean };
type Answer = Summary & { body_vi: string; title_en: string; body_en: string; revision: number; questions: string[] };

const root = "/admin/knowledge";
const copy = {
  vi: {
    title: "Dạy trợ lý", loading: "Đang tải…", failed: "Chưa hoàn tất. Tải lại trang rồi thử lại.",
    gaps: "Câu cần xem lại", none: "Không còn câu nào đang chờ.",
    gapsHelp: "Trợ lý chưa trả lời tốt những câu này. Chỉ cho nó một lần, những câu gần giống sẽ được trả lời đúng ngay. Thông tin riêng của khách đã được bỏ đi, và câu hỏi tự xóa sau 90 ngày. Câu bạn đem dạy trợ lý thì được giữ lại.",
    reasons: { unknown: "Cửa hàng chưa có thông tin này", handover: "Đã chuyển cho nhân viên", unhelpful: "Khách báo chưa hữu ích", fallback: "Trợ lý không trả lời được" } as Record<string, string>,
    before: "Trước đó khách hỏi: ", said: "Trợ lý đáp: ", means: "Câu này hỏi về", choose: "Chọn một câu trả lời", teach: "Dạy trợ lý", drop: "Bỏ qua",
    write: "Chưa có câu nào hợp, viết câu trả lời mới",
    answers: "Câu trả lời của cửa hàng", search: "Tìm câu trả lời", add: "Thêm câu trả lời",
    answersHelp: "Giá, tồn kho, thông số, cỡ xe và phí giao trợ lý tự đọc từ dữ liệu. Quy định, dịch vụ và lời khuyên thì nó chỉ nói theo các câu đang dùng ở đây.",
    draft: "Bản nháp", name: "Tên câu trả lời", body: "Câu trả lời", nameEn: "Tên tiếng Anh", bodyEn: "Câu trả lời tiếng Anh",
    english: "Bỏ trống thì khách hỏi tiếng Anh nhận ý của câu tiếng Việt.",
    questions: "Khách hay hỏi thế nào", lines: "Mỗi dòng một câu, viết như khách nhắn. Càng nhiều cách nói, trợ lý tìm càng đúng.",
    save: "Lưu thay đổi", publish: "Cho trợ lý dùng", stop: "Ngừng dùng", keep: "Lưu nháp", saved: "Đã lưu.",
    conflict: "Có người vừa sửa câu này. Tải lại trang rồi sửa tiếp.",
  },
  en: {
    title: "Teach the assistant", loading: "Loading…", failed: "Not completed. Reload the page and try again.",
    gaps: "Questions to review", none: "Nothing is waiting.",
    gapsHelp: "The assistant did not answer these well. Show it once, and questions like them are answered right away. Private details are taken out, and a question deletes itself after 90 days. One that you teach the assistant is kept.",
    reasons: { unknown: "The shop has not written this down", handover: "Sent to staff", unhelpful: "Marked not helpful", fallback: "The assistant had no answer" } as Record<string, string>,
    before: "Asked before that: ", said: "The assistant said: ", means: "This question is about", choose: "Choose an answer", teach: "Teach the assistant", drop: "Dismiss",
    write: "Nothing fits, so write a new answer",
    answers: "Answers of the shop", search: "Search the answers", add: "Add an answer",
    answersHelp: "The assistant reads prices, stock, specifications, sizes and delivery fees from the data. For rules, services and advice it only says what is in use here.",
    draft: "Draft", name: "Name of the answer", body: "Answer", nameEn: "Name in English", bodyEn: "Answer in English",
    english: "Without these, visitors who write in English get the sense of the Vietnamese answer.",
    questions: "How visitors ask", lines: "One question a line, in the words of visitors. The more ways of asking, the better the assistant finds it.",
    save: "Save changes", publish: "Let the assistant use it", stop: "Stop using", keep: "Save draft", saved: "Saved.",
    conflict: "Someone has just changed this answer. Reload the page before you go on.",
  },
};

const plain = (words: string) => words.normalize("NFD").replace(/\p{M}/gu, "").replace(/đ/gi, "d").toLowerCase();

function keyOf(title: string, used: string[]) {
  const base = plain(title).replace(/[^a-z0-9]+/g, "-").slice(0, 50).replace(/^-+|-+$/g, "") || "answer";
  let key = base;
  for (let number = 2; used.includes(key); number++) key = `${base}-${number}`;
  return key;
}

/** One answer to write or to change. gap: the question it is written for. */
function AnswerForm({ locale, answer, used, gap, onSaved }: {
  locale: Locale; answer?: Answer; used: string[]; gap?: number; onSaved: (saved: Answer) => void;
}) {
  const text = copy[locale];
  const [status, setStatus] = useState<"" | "saving" | "saved" | "conflict" | "failed">("");

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const fields = new FormData(form);
    const field = (name: string) => String(fields.get(name) ?? "").trim();
    const button = (event.nativeEvent as SubmitEvent).submitter as HTMLButtonElement | null;
    const questions = field("questions").split("\n").map((line) => line.trim()).filter(Boolean);
    setStatus("saving");
    try {
      const saved = await request<Answer>(`${root}/answers/${answer?.key ?? keyOf(field("title_vi"), used)}`, {
        method: "PUT",
        body: JSON.stringify({
          title_vi: field("title_vi"), body_vi: field("body_vi"), title_en: field("title_en"), body_en: field("body_en"),
          questions, removed: answer?.questions.filter((line) => !questions.includes(line)) ?? [],
          published: button?.value === "publish", revision: answer?.revision ?? 0, gaps: gap === undefined ? [] : [gap],
        }),
      });
      setStatus("saved");
      if (!answer) form.reset();
      onSaved(saved);
    } catch (error) {
      setStatus(error instanceof RequestError && error.status === 409 ? "conflict" : "failed");
    }
  }

  const live = !!answer?.published;
  const publish = <Button type="submit" value="publish">{live ? text.save : text.publish}</Button>;
  const draft = <Button type="submit" value="draft" variant="outline">{live ? text.stop : text.keep}</Button>;
  return <form onSubmit={(event) => void save(event)}>
    <fieldset disabled={status === "saving"}>
      <label>{text.name}<Input name="title_vi" required maxLength={200} defaultValue={answer?.title_vi} /></label>
      <label>{text.body}<Textarea name="body_vi" required maxLength={2000} rows={4} defaultValue={answer?.body_vi} /></label>
      <label>{text.questions}<Textarea name="questions" rows={4} defaultValue={answer?.questions.join("\n")} /></label>
      <small>{text.lines}</small>
      <label>{text.nameEn}<Input name="title_en" maxLength={200} defaultValue={answer?.title_en} /></label>
      <label>{text.bodyEn}<Textarea name="body_en" maxLength={2000} rows={3} defaultValue={answer?.body_en} /></label>
      <small>{text.english}</small>
      {/* Enter presses the first button, which therefore leaves a draft a draft. */}
      <div className="staff-actions">{live ? <>{publish}{draft}</> : <>{draft}{publish}</>}</div>
      {status === "saved" && <p role="status">{text.saved}</p>}
      {(status === "conflict" || status === "failed") && <p role="alert">{text[status]}</p>}
    </fieldset>
  </form>;
}

/** An answer in the list. It is loaded when somebody opens it. */
function Entry({ locale, summary, used, onSaved }: { locale: Locale; summary: Summary; used: string[]; onSaved: (saved: Answer) => void }) {
  const text = copy[locale];
  const [open, setOpen] = useState(false);
  const { data, error, setData } = useAdminData<Answer>(open ? `${root}/answers/${summary.key}` : null);
  return <details className="admin-panel" onToggle={(event) => setOpen(event.currentTarget.open)}>
    <summary>{summary.title_vi} {!summary.published && <small>{text.draft}</small>}</summary>
    {data ? <AnswerForm locale={locale} answer={data} used={used} onSaved={(saved) => { setData(saved); onSaved(saved); }} />
      : <p role={error ? "alert" : "status"}>{error ? text.failed : text.loading}</p>}
  </details>;
}

/** What visitors got no good answer to, and everything the shop has told the assistant. */
export function StaffKnowledge({ locale }: { locale: Locale }) {
  const text = copy[locale];
  const gaps = useAdminData<Gap[]>(`${root}/gaps`);
  const answers = useAdminData<Summary[]>(`${root}/answers`);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const [wanted, setWanted] = useState("");
  const all = answers.data ?? [];
  const used = all.map(({ key }) => key);
  const found = all.filter(({ title_vi }) => plain(wanted).split(/\s+/).every((word) => plain(title_vi).includes(word)));

  const done = (id: number) => gaps.setData((gaps.data ?? []).filter((gap) => gap.id !== id));
  const saved = ({ key, title_vi, published }: Answer) => answers.setData([...all.filter((one) => one.key !== key), { key, title_vi, published }]
    .sort((left, right) => left.title_vi.localeCompare(right.title_vi, "vi")));

  async function resolve(id: number, answer: string | null) {
    setBusy(true);
    setFailed(false);
    try {
      await request(`${root}/gaps/${id}`, { method: "POST", body: JSON.stringify({ answer }) });
      done(id);
    } catch {
      setFailed(true);
    } finally {
      setBusy(false);
    }
  }

  return <div className="staff-panels staff-knowledge">
    <h1>{text.title}</h1>
    {(failed || gaps.error || answers.error) && <p role="alert">{text.failed}</p>}

    <section aria-labelledby="gaps">
      <h2 id="gaps">{text.gaps}</h2>
      <p>{text.gapsHelp}</p>
      {!gaps.data && !gaps.error && <p role="status">{text.loading}</p>}
      {gaps.data?.length === 0 && <p>{text.none}</p>}
      {answers.data && gaps.data?.map((gap) => <article key={gap.id} className="admin-panel">
        <h3>{gap.question}</h3>
        <small>{text.reasons[gap.reason] ?? gap.reason}, {new Date(gap.at).toLocaleString(locale, { timeZone: "Asia/Ho_Chi_Minh", dateStyle: "short", timeStyle: "short" })}</small>
        {(gap.before || gap.answer) && <blockquote>
          {gap.before && <p>{text.before}{gap.before}</p>}
          {gap.answer && <p>{text.said}{gap.answer}</p>}
        </blockquote>}
        <form className="staff-actions" onSubmit={(event) => {
          event.preventDefault();
          void resolve(gap.id, String(new FormData(event.currentTarget).get("answer")));
        }}>
          <label>{text.means}<NativeSelect name="answer" required defaultValue={gap.closest ?? ""}>
            <NativeSelectOption value="" disabled>{text.choose}</NativeSelectOption>
            {all.map(({ key, title_vi }) => <NativeSelectOption key={key} value={key}>{title_vi}</NativeSelectOption>)}
          </NativeSelect></label>
          <Button type="submit" disabled={busy}>{text.teach}</Button>
          <Button type="button" variant="outline" disabled={busy} onClick={() => void resolve(gap.id, null)}>{text.drop}</Button>
        </form>
        <details><summary>{text.write}</summary>
          <AnswerForm locale={locale} used={used} gap={gap.id} onSaved={(answer) => { saved(answer); done(gap.id); }} />
        </details>
      </article>)}
    </section>

    <section aria-labelledby="answers">
      <h2 id="answers">{text.answers}</h2>
      <p>{text.answersHelp}</p>
      <details className="admin-panel"><summary>{text.add}</summary><AnswerForm locale={locale} used={used} onSaved={saved} /></details>
      <Input type="search" aria-label={text.search} placeholder={text.search} value={wanted} onChange={(event) => setWanted(event.target.value)} />
      {found.map((one) => <Entry key={one.key} locale={locale} summary={one} used={used} onSaved={saved} />)}
    </section>
  </div>;
}
