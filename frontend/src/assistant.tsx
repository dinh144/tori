import { useEffect, useRef, useState } from "react";
import { ThumbsDown, ThumbsUp } from "lucide-react";
import { Link, useLocation } from "react-router";
import { formatPrice, type Locale } from "./api";
import { readAssistant, type AssistantCard, type AssistantProposal } from "./assistant-stream";
import { AssistantTrace, correctedNote, readingQuestion, stepNames, type AnswerTrace } from "./assistant-trace";
import { BirdMark } from "./bird-mark";
import { useCart } from "./cart";
import { Button } from "./components/ui/button";
import { Checkbox } from "./components/ui/checkbox";
import { Input } from "./components/ui/input";
import { Message, MessageContent } from "./components/ui/message";
import { NativeSelect, NativeSelectOption } from "./components/ui/native-select";
import { Poster } from "./media";
import "./assistant.css";

const styles = {
  city: ["Đường phố", "City"], road: ["Đường trường", "Road"],
  mtb: ["Địa hình", "Mountain"], gravel: ["Đường sỏi", "Gravel"],
  "e-bike": ["Xe điện", "E-bike"], kids: ["Trẻ em", "Kids"], folding: ["Xe gấp", "Folding"],
};
type Choice = { sku: string; slug: string; name: string; options: Record<string, string>; unit_vnd: number; poster_path: string | null };
type Proposal = Pick<Choice, "sku" | "options" | "unit_vnd"> & { id: string; expires_at: string; quantity: number; previous_quantity: number };
const states = {
  pending: ["Đang chờ thanh toán", "Awaiting payment"], checking: ["Đang kiểm tra", "Checking payment"],
  kept: ["Đã xác nhận", "Confirmed"], closed: ["Đã đóng", "Closed"],
};
type Status = { status: keyof typeof states; eta: string | null };
type Filters = { locale: Locale; style: string; size: string; budget_vnd: number };

const chatCopy = {
  vi: {
    title: "Trò chuyện với AI Tori", lead: "Hỏi về xe, phụ kiện, cỡ xe, tồn kho hoặc đơn hàng của bạn.",
    privacy: "Đừng nhập tên, số điện thoại, email, địa chỉ, số giấy tờ hay thông tin thanh toán.",
    question: "Câu hỏi cho AI", ask: "Gửi câu hỏi", stop: "Dừng trả lời",
    stopped: "Đã dừng câu trả lời.", complete: "AI đã trả lời.",
    fallback: "AI chưa thể trả lời. Bạn có thể dùng bộ lọc xe hoặc hỏi nhân viên.",
    cut: "Câu trả lời ở trên bị ngắt giữa chừng nên có thể thiếu.",
    limit: "Bạn đã dùng hết số câu hỏi AI của hôm nay. AI mở lại lúc 0 giờ đêm nay, giờ Việt Nam. Bạn có thể dùng bộ lọc xe hoặc hỏi nhân viên.",
    resting: "AI đang tạm nghỉ. Bạn có thể dùng bộ lọc xe hoặc hỏi nhân viên.",
    signIn: "Phiên đăng nhập đã hết. Hãy đăng nhập lại rồi hỏi tiếp.",
    cannot: "AI không đặt hàng, thanh toán, sửa hay hủy đơn, và không giảm giá được. Những việc đó hãy hỏi nhân viên.",
    basis: "Sản phẩm AI đã tra cho câu trả lời này", filtered: "Xe khớp với bộ lọc của bạn",
    tooMany: "Đang có nhiều người hỏi cùng lúc. Hãy đợi một phút rồi hỏi lại.",
    paused: "AI đã dừng trong cuộc trò chuyện này. Hãy quay lại trang hỗ trợ.",
    staff: "Trò chuyện với nhân viên", share: "Gửi kèm tóm tắt này cho nhân viên", asked: "Khách hỏi", replied: "AI đã trả lời",
    summary: "Yêu cầu nhân viên giúp qua trợ lý AI.", products: "Sản phẩm đã xem", comparison: "So sánh sản phẩm",
    reasons: { product: "Cần hỏi về sản phẩm.", fit: "Cần kiểm tra cỡ xe hoặc độ tương thích.", order: "Cần trợ giúp về đơn hàng.", complaint: "Cần trao đổi với nhân viên.", other: "Chưa chọn chủ đề hỗ trợ." },
    product: "Sản phẩm", price: "Giá", stock: "Tồn kho", contact: "Hỏi giá tại cửa hàng", you: "Bạn", ai: "AI Tori",
    from: "Từ", amount: (count: number) => `Còn ${count} sản phẩm`, soldOut: "Hết hàng",
    proposal: "Kiểm tra trước khi thêm vào giỏ", confirm: "Xác nhận thêm vào giỏ", dismiss: "Bỏ qua",
    rate: "Đánh giá câu trả lời", helpful: "Hữu ích", unhelpful: "Chưa hữu ích", rated: "Cảm ơn bạn đã đánh giá.", rateFailed: "Chưa gửi được đánh giá. Vui lòng thử lại.",
    cartQuantity: "Số lượng trong giỏ sau khi xác nhận", expires: "Xác nhận trước",
    cartAdded: "Đã thêm vào giỏ.", cartFailed: "Đề xuất không còn hiệu lực. Vui lòng hỏi lại.",
    productTitle: "Hỏi AI Tori về sản phẩm này", productLead: "Chọn một câu hỏi hoặc tự viết câu của bạn.",
    suggestions: ["Tìm xe đi làm dưới 16 triệu", "Cao 170 cm thì chọn cỡ xe gì?", "Đơn của tôi tới đâu rồi?"],
  },
  en: {
    title: "Chat with Tori AI", lead: "Ask about bikes, gear, sizing, availability, or your own orders.",
    privacy: "Do not enter names, phone numbers, email addresses, street addresses, ID numbers, or payment details.",
    question: "Question for AI", ask: "Send question", stop: "Stop answer",
    stopped: "Answer stopped.", complete: "AI replied.",
    fallback: "AI could not answer. Try the bike filter or ask staff.",
    cut: "The answer above was cut short and may be incomplete.",
    limit: "You have used all AI questions for today. AI opens again at midnight, Vietnam time. Try the bike filter or ask staff.",
    resting: "AI is taking a break. Try the bike filter or ask staff.",
    signIn: "Your sign-in has ended. Sign in again to keep asking.",
    cannot: "AI cannot place, pay for, change or cancel orders, and cannot give discounts. Ask staff for those.",
    basis: "Products AI looked up for this answer", filtered: "Bikes that match your filter",
    tooMany: "Many people are asking right now. Wait one minute and ask again.",
    paused: "AI is paused for this conversation. Return to support.",
    staff: "Talk to staff", share: "Attach this summary for staff", asked: "Customer asked", replied: "AI replied",
    summary: "Customer requested help from staff via the AI assistant.", products: "Products viewed", comparison: "Product comparison",
    reasons: { product: "Help with a product.", fit: "Help with sizing or compatibility.", order: "Help with an order.", complaint: "The customer wants to talk to staff.", other: "No support topic was selected." },
    product: "Product", price: "Price", stock: "Stock", contact: "Ask the shop for pricing", you: "You", ai: "Tori AI",
    from: "From", amount: (count: number) => `${count} in stock`, soldOut: "Out of stock",
    proposal: "Review before adding to cart", confirm: "Confirm add to cart", dismiss: "Dismiss",
    rate: "Rate this answer", helpful: "Helpful", unhelpful: "Not helpful", rated: "Thanks for your rating.", rateFailed: "The rating was not sent. Please try again.",
    cartQuantity: "Quantity in cart after confirmation", expires: "Confirm before",
    cartAdded: "Added to cart.", cartFailed: "This proposal is no longer valid. Please ask again.",
    productTitle: "Ask Tori AI about this product", productLead: "Pick a question or write your own.",
    suggestions: ["Find a commuter bike under 16 million VND", "What frame size should I try at 170 cm?", "Where are my orders?"],
  },
};

/** Why there is no answer. A reason the visitor cannot act on gets the general sentence. */
function noticeText(code: string, copy: typeof chatCopy.vi) {
  switch (code) {
    case "bot_paused": return copy.paused;
    case "too_many": return copy.tooMany;
    case "turn_limit": return copy.limit;
    case "session_required": return copy.signIn;
    case "disabled": case "budget": case "no_model": return copy.resting;
    default: return copy.fallback;
  }
}

function AssistantChat({ locale, threadId, product, questions, getFilters, manualSummary }: {
  locale: Locale;
  threadId?: string;
  product?: { slug: string; name: string };
  questions?: string[];
  getFilters: () => Filters | undefined;
  manualSummary: string[];
}) {
  const copy = chatCopy[locale];
  const { invalidate } = useCart();
  const controller = useRef<AbortController | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const recent = useRef<string[]>(product ? [product.slug] : []);
  const [draft, setDraft] = useState("");
  const [history, setHistory] = useState<({ question: string; answer: string } & AnswerTrace)[]>([]);
  const [cards, setCards] = useState<AssistantCard[]>([]);
  const [viewed, setViewed] = useState<{ slug: string; name: string }[]>(product ? [product] : []);
  const [comparison, setComparison] = useState<AssistantCard[]>([]);
  const [proposal, setProposal] = useState<AssistantProposal>();
  const [phase, setPhase] = useState("");
  const [announcement, announce] = useState("");
  const [notice, setNotice] = useState("");
  const [staffTopic, setStaffTopic] = useState<keyof typeof copy.reasons>("other");
  const [replying, setReplying] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [share, setShare] = useState("");
  const [cartStatus, setCartStatus] = useState("");
  const [turnId, setTurnId] = useState("");
  const [helpful, setHelpful] = useState<boolean>();
  const [rateStatus, setRateStatus] = useState("");

  useEffect(() => () => controller.current?.abort(), []);

  /** An offer or a card from an answer that failed must not stay on screen. */
  function clearResults() {
    setCards([]);
    setComparison([]);
    setProposal(undefined);
  }

  async function ask(value: string) {
    const question = value.trim();
    if (!question || controller.current || confirming) return;
    const active = new AbortController();
    controller.current = active;
    setDraft("");
    setHistory((current) => [...current.slice(-4), { question, answer: "", steps: [], corrected: 0 }]);
    clearResults();
    setCartStatus("");
    setTurnId("");
    setHelpful(undefined);
    setRateStatus("");
    setShare("");
    setNotice("");
    setStaffTopic("other");
    setReplying(true);
    setPhase("");
    announce(readingQuestion(locale));
    let answer = "";
    let corrected = 0;
    let failure = "";
    const update = (change: (last: { answer: string } & AnswerTrace) => Partial<{ answer: string } & AnswerTrace>) =>
      setHistory((current) => [...current.slice(0, -1), { ...current.at(-1)!, ...change(current.at(-1)!) }]);
    const deadline = window.setTimeout(() => active.abort("timeout"), 30_000); // The server stops at 20 s.
    input.current?.focus();
    try {
      const response = await fetch("/api/chat/stream", {
        method: "POST", signal: active.signal,
        headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
        body: JSON.stringify({ message: question, locale, thread_id: threadId, product_ids: recent.current, filters: getFilters() }),
      });
      await readAssistant(response, ({ name, data }) => {
        if (active.signal.aborted) return;
        if (name === "status") {
          if ("corrected" in data) {
            corrected = data.corrected;
            update(() => ({ corrected: data.corrected }));
          } else if ("tool" in data && Object.hasOwn(stepNames[locale], data.tool)) {
            update(({ steps }) => ({ steps: [...steps.filter(({ step }) => step !== data.step), data] }));
            if (!data.state) announce(`${stepNames[locale][data.tool]}…`); // The results wait in the trace.
          }
        } else if (name === "text") {
          answer = [answer, data].filter(Boolean).join(" ");
          const checkedAnswer = answer;
          update(() => ({ answer: checkedAnswer }));
        } else if (name === "cards") {
          if (data.comparison) setComparison(data.items);
          setCards((previous) => [...new Map([...previous, ...data.items].map((item) => [item.slug, item])).values()]);
          setViewed((previous) => [...data.items, ...previous.filter(({ slug }) => !data.items.some((item) => item.slug === slug))].slice(0, 4));
        } else if (name === "proposal") {
          setProposal(data);
        } else if (name === "notice") {
          setNotice(data.code);
          failure = data.code;
          if (data.reason && Object.hasOwn(copy.reasons, data.reason)) setStaffTopic(data.reason as keyof typeof copy.reasons);
          if (data.code !== "handover") clearResults();
        } else if (name === "done") {
          recent.current = [...new Set([...data.product_ids, ...recent.current])].slice(0, 8);
          setPhase(data.mode);
          update(() => ({ ended: data.mode === "fallback" ? "fallback" : "done" }));
          if (data.mode !== "fallback") setTurnId(data.turn_id);
          announce((data.mode === "fallback" ? [noticeText(failure, copy), answer && copy.cut]
            : [copy.complete, answer, corrected > 0 && correctedNote(locale, corrected)]).filter(Boolean).join(" "));
        }
      });
      if (active.signal.aborted) throw new Error("stopped");
    } catch (error) {
      if (active.signal.aborted && active.signal.reason !== "timeout") {
        setPhase("stopped");
        update(() => ({ ended: "stopped" }));
        setProposal(undefined);
        announce([copy.stopped, answer && copy.cut].filter(Boolean).join(" "));
      } else {
        const code = error instanceof Error ? error.message : "unavailable";
        clearResults();
        setNotice(code);
        setPhase("fallback");
        update(() => ({ ended: "fallback" }));
        announce([noticeText(code, copy), answer && copy.cut].filter(Boolean).join(" "));
      }
    } finally {
      window.clearTimeout(deadline);
      if (controller.current === active) controller.current = null;
      setReplying(false);
    }
  }

  async function confirm() {
    if (!proposal || confirming || replying) return;
    setConfirming(true);
    try {
      await send({ confirmed: true }, `/api/chat/proposals/${proposal.id}/confirm`);
      invalidate();
      setCartStatus(copy.cartAdded);
    } catch {
      setCartStatus(copy.cartFailed);
    } finally {
      setConfirming(false);
      setProposal(undefined);
    }
  }

  async function rate(value: boolean) {
    const response = await fetch(`/api/chat/turns/${turnId}/rating`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ helpful: value }),
    }).catch(() => undefined);
    if (response?.ok) setHelpful(value);
    setRateStatus(response?.ok ? copy.rated : copy.rateFailed);
  }

  const link = (item: AssistantCard) => `${item.kind === "bike" ? "/bikes/" : "/gear/"}${item.slug}`;
  const price = (item: AssistantCard) => item.from_price_vnd === null
    ? copy.contact : `${copy.from} ${formatPrice(item.from_price_vnd, locale, "VND")}`;
  // The customer's own last two questions, not a paraphrase: a request for staff alone says little.
  const replied = history.findLast(({ answer }) => answer)?.answer;
  const summary = history.length ? [
    `${copy.summary} ${copy.reasons[staffTopic]}`,
    ...(viewed.length ? [`${copy.products}: ${viewed.map((item) => item.name).join(" · ")}`] : []),
    `${copy.asked}: ${history.slice(-2).map(({ question }) => `“${question}”`).join(" → ")}`,
    ...(replied ? [`${copy.replied}: ${replied.length > 300 ? `${replied.slice(0, 300)}…` : replied}`] : []),
    ...manualSummary,
  ] : manualSummary;
  const summaryKey = summary.join("\n");
  const suggestions = questions ?? copy.suggestions;
  const labels = [...new Set(comparison.flatMap((item) => Object.keys(item.specs ?? {})))].slice(0, 8);

  return <section className="assistant-chat" aria-labelledby="assistant-chat-heading">
    <div className="guide-label"><BirdMark /> <span>AI</span></div>
    <h2 id="assistant-chat-heading">{product ? copy.productTitle : copy.title}</h2>
    <p>{product ? copy.productLead : copy.lead}</p>
    <small>{copy.cannot}</small>
    <div className="assistant-suggestions">
      {suggestions.map((question) => <Button key={question} variant="outline" disabled={replying || confirming || notice === "bot_paused"}
        onClick={() => void ask(question)}>{question}</Button>)}
    </div>
    <form className="assistant-compose" onSubmit={(event) => { event.preventDefault(); void ask(draft); }}>
      <label>{copy.question}<Input ref={input} value={draft} onChange={(event) => setDraft(event.target.value)}
        maxLength={640} autoComplete="off" aria-describedby="assistant-privacy" /></label>
      <small id="assistant-privacy">{copy.privacy}</small>
      <div className="assistant-suggestions">
        <Button type="submit" disabled={replying || confirming || !draft.trim() || notice === "bot_paused"}>{copy.ask}</Button>
        {replying && <Button type="button" variant="outline" onClick={() => { controller.current?.abort(); input.current?.focus(); }}>{copy.stop}</Button>}
      </div>
    </form>
    <p className="sr-only" aria-live="polite" aria-atomic="true">{announcement}</p>
    <div className="assistant-history">
      {history.map(({ question, answer, ...trace }, index) => <div key={index} className="assistant-exchange">
        <Message align="end"><MessageContent><b>{copy.you}</b><p>{question}</p></MessageContent></Message>
        <AssistantTrace {...trace} locale={locale} />
        {answer && <Message><MessageContent><b>{copy.ai}</b><p>{answer}</p></MessageContent></Message>}
      </div>)}
    </div>
    {turnId && <div className="assistant-suggestions" role="group" aria-label={copy.rate}>
      <Button variant="outline" size="icon" aria-label={copy.helpful} aria-pressed={helpful === true} onClick={() => void rate(true)}><ThumbsUp aria-hidden="true" /></Button>
      <Button variant="outline" size="icon" aria-label={copy.unhelpful} aria-pressed={helpful === false} onClick={() => void rate(false)}><ThumbsDown aria-hidden="true" /></Button>
      {rateStatus && <small role="status">{rateStatus}</small>}
    </div>}
    {phase === "stopped" && <p>{copy.stopped}</p>}
    {notice && notice !== "handover" && <p>{noticeText(notice, copy)}</p>}
    {(phase === "stopped" || phase === "fallback") && history.at(-1)?.answer && <p>{copy.cut}</p>}
    {!!cards.length && <small>{phase === "fallback" ? copy.filtered : copy.basis}</small>}
    {!!cards.length && <ul className="assistant-cards" aria-label={copy.products}>
      {cards.map((item) => <li key={item.slug}>
        <Poster name={item.name} locale={locale} path={item.poster_path ?? undefined} />
        <div><Link to={link(item)}>{item.name}</Link><p>{price(item)}</p>
          {item.available !== null && <small>{item.available > 0 ? copy.amount(item.available) : copy.soldOut}</small>}</div>
      </li>)}
    </ul>}
    {comparison.length > 1 && <div className="assistant-comparison" tabIndex={0} role="region" aria-label={copy.comparison}>
      <table>
        <caption>{copy.comparison}</caption>
        <thead><tr><th scope="col">{copy.product}</th>{comparison.map((item) => <th scope="col" key={item.slug}>{item.name}</th>)}</tr></thead>
        <tbody>
          <tr><th scope="row">{copy.price}</th>{comparison.map((item) => <td key={item.slug}>{price(item)}</td>)}</tr>
          <tr><th scope="row">{copy.stock}</th>{comparison.map((item) => <td key={item.slug}>{item.available === null ? "—" : copy.amount(item.available)}</td>)}</tr>
          {labels.map((label) => <tr key={label}><th scope="row">{label.replaceAll("_", " ")}</th>{comparison.map((item) => {
            const value = item.specs?.[label];
            return <td key={item.slug}>{typeof value === "number" || typeof value === "string" ? value : "—"}</td>;
          })}</tr>)}
        </tbody>
      </table>
    </div>}
    {proposal && <div className="assistant-proposal">
      <strong>{copy.proposal}</strong><p>{proposal.sku} · {proposal.quantity} × {formatPrice(proposal.unit_vnd, locale, "VND")}</p>
      {!!Object.keys(proposal.options).length && <p>{Object.values(proposal.options).join(" · ")}</p>}
      <p>{copy.cartQuantity}: {proposal.previous_quantity + proposal.quantity}</p>
      <small>{copy.expires} {new Date(proposal.expires_at).toLocaleTimeString(locale)}</small>
      <div className="assistant-suggestions">
        <Button disabled={confirming || replying} onClick={() => void confirm()}>{copy.confirm}</Button>
        <Button variant="outline" disabled={confirming} onClick={() => setProposal(undefined)}>{copy.dismiss}</Button>
      </div>
    </div>}
    {cartStatus && <p role="status">{cartStatus}</p>}
    <div className="handoff">
      {!!summaryKey && <label><Checkbox checked={share === summaryKey} onCheckedChange={(checked) => setShare(checked ? summaryKey : "")} />{copy.share}</label>}
      {!!summaryKey && <blockquote aria-label={copy.share}>{summary.map((line, index) => <p key={index}>{line}</p>)}</blockquote>}
      <Link to="/support" state={{ threadId, ...(summaryKey && share === summaryKey ? { shoppingChat: summary } : {}) }}>{copy.staff} →</Link>
    </div>
  </section>;
}

async function send<T>(body: object, path = "/api/chat"): Promise<T> {
  const response = await fetch(path, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  if (response.status === 409 && (await response.json()).detail === "bot_paused") throw "bot_paused";
  if (!response.ok) throw response.status;
  return response.json();
}

const noFilters = () => undefined;

export function ProductQuestions({ locale, slug, name }: { locale: Locale; slug: string; name: string }) {
  const [questions, setQuestions] = useState<string[]>([]);
  useEffect(() => {
    const controller = new AbortController();
    // Without suggestions the question box still works.
    void fetch(`/api/chat/questions/${encodeURIComponent(slug)}?locale=${locale}`, { signal: controller.signal })
      .then((response) => response.ok ? response.json() : []).then(setQuestions, () => undefined);
    return () => controller.abort();
  }, [locale, slug]);
  return <AssistantChat locale={locale} product={{ slug, name }} questions={questions} getFilters={noFilters} manualSummary={[]} />;
}

export function Assistant({ locale }: { locale: Locale }) {
  const { invalidate } = useCart();
  const { state } = useLocation();
  const threadId = typeof state?.threadId === "string" ? state.threadId : undefined;
  const filter = useRef<HTMLFormElement>(null);
  const vi = locale === "vi";
  const language = vi ? 0 : 1;
  const money = (value: number) => formatPrice(value, locale, "VND");
  const [busy, setBusy] = useState(false);
  const [choices, setChoices] = useState<Choice[]>();
  const [proposal, setProposal] = useState<Proposal>();
  const [added, setAdded] = useState("");
  const [error, setError] = useState("");
  const [order, setOrder] = useState<Status>();
  const [shoppingChat, setShoppingChat] = useState<string[]>([]);

  function getFilters(): Filters | undefined {
    if (!filter.current) return;
    const values = new FormData(filter.current);
    const style = String(values.get("style") || "city");
    const size = String(values.get("size") || "M").trim();
    const budget_vnd = Number(values.get("budget") || Number.MAX_SAFE_INTEGER);
    if (size && Number.isSafeInteger(budget_vnd) && budget_vnd > 0) return { locale, style, size, budget_vnd };
  }

  function reset() {
    setChoices(undefined);
    setProposal(undefined);
    setAdded("");
    setError("");
    setShoppingChat([]);
  }

  async function run(action: () => Promise<void>, checkingOrder = false) {
    setBusy(true);
    setError("");
    try {
      await action();
    } catch (code) {
      if (checkingOrder) {
        setError(vi ? "Không tìm thấy đơn trong tài khoản này. Hãy kiểm tra mã đơn và đăng nhập." : "No matching order in this account. Check the order ID and sign in.");
      } else if (code === "bot_paused") {
        reset();
        setError(vi ? "Trợ lý đã dừng trong cuộc trò chuyện này. Hãy quay lại trang hỗ trợ." : "The assistant is paused for this conversation. Return to support.");
      } else if (code === 409 || code === 404 || code === 401) {
        reset();
        setError(vi ? "Lựa chọn không còn hiệu lực. Tìm lại xe và xác nhận thông tin mới." : "This selection is no longer valid. Find a bike again and confirm the updated details.");
      } else {
        setError(vi ? "Chưa nhận được phản hồi. Vui lòng thử lại." : "No response yet. Please try again.");
      }
    } finally {
      setBusy(false);
    }
  }

  return <section className="assistant">
    <div className="assistant-main">
      <AssistantChat key={`${locale}:${threadId ?? ""}`} locale={locale} threadId={threadId} getFilters={getFilters} manualSummary={shoppingChat} />
    </div>
    <div className="assistant-filter">
      <div className="guide-label"><BirdMark />{vi ? "Trợ lý Tori" : "Tori assistant"}</div>
      <h1>{vi ? "Bạn thích đạp xe ở đâu?" : "Where do you ride?"}</h1>
      <form ref={filter} onChange={reset} onSubmit={(event) => {
        event.preventDefault();
        const values = new FormData(event.currentTarget);
        const style = String(values.get("style")) as keyof typeof styles;
        const size = String(values.get("size")).trim();
        const budget_vnd = Number(values.get("budget"));
        void run(async () => {
          const bikes = await send<Choice[]>({ intent: "recommend", locale, style, size, budget_vnd, thread_id: threadId });
          reset();
          setChoices(bikes);
          setShoppingChat([
            [styles[style][language], size, money(budget_vnd)].join(" · "),
            ...bikes.map((bike) => [bike.name, bike.sku, money(bike.unit_vnd)].join(" · ")),
          ]);
        });
      }}>
        <label>{vi ? "Kiểu xe" : "Ride style"}
          <NativeSelect name="style" disabled={busy}>{Object.entries(styles).map(([key, names]) =>
            <NativeSelectOption key={key} value={key}>{names[language]}</NativeSelectOption>)}</NativeSelect>
        </label>
        <label>{vi ? "Cỡ khung" : "Frame size"}<Input required maxLength={100} name="size" defaultValue="M" disabled={busy} /></label>
        <label>{vi ? "Ngân sách tối đa (VND)" : "Maximum budget (VND)"}
          <Input name="budget" required type="number" min="1" max={Number.MAX_SAFE_INTEGER} inputMode="numeric" disabled={busy} />
        </label>
        <small>{vi ? "Tori chỉ đối chiếu nhãn cỡ xe. " : "Tori matches size labels only. "}<Link to="/fit">{vi ? "Tra bảng cỡ xe" : "Check size charts"}</Link></small>
        <Button type="submit" disabled={busy}>{vi ? "Tìm xe" : "Find a bike"}</Button>
      </form>
      <details>
        <summary>{vi ? "Theo dõi đơn của tôi" : "Track my order"}</summary>
        <form onChange={() => setOrder(undefined)} onSubmit={(event) => {
          event.preventDefault();
          const order_id = new FormData(event.currentTarget).get("order");
          setOrder(undefined);
          void run(async () => setOrder(await send<Status>({ intent: "status", order_id })), true);
        }}>
          <Link to="/account">{vi ? "Đăng nhập để xem mã đơn" : "Sign in to find your order ID"}</Link>
          <label>{vi ? "Mã đơn" : "Order ID"}<Input name="order" required disabled={busy} /></label>
          <Button type="submit" variant="outline" disabled={busy}>{vi ? "Xem trạng thái" : "Check status"}</Button>
          {order && <p role="status">{states[order.status][language]} · {order.eta
            ? (vi ? "Dự kiến " : "Expected ") + new Date(order.eta).toLocaleDateString(locale, { timeZone: "Asia/Ho_Chi_Minh" })
            : (vi ? "Chưa có ngày dự kiến" : "No ETA available")}</p>}
        </form>
      </details>
      {error && <p role="alert">{error}</p>}
    </div>
    {choices && <div className="bike-answers" aria-live="polite" aria-busy={busy}>
      {choices?.length === 0 && <p>{vi ? "Không có xe phù hợp đang còn hàng. Thử kiểu xe hoặc ngân sách khác." : "No matching bikes in stock. Try another ride style or budget."}</p>}
      {choices?.map((bike) => {
        const review = proposal?.sku === bike.sku ? proposal : undefined;
        const item = review ?? bike;
        return <article key={bike.sku}>
          <Poster name={bike.name} locale={locale} path={bike.poster_path ?? undefined} />
          <div className="bike-answer">
            <h2><Link to={"/bikes/" + bike.slug}>{bike.name}</Link></h2>
            <p>{vi ? "Còn hàng đúng cỡ" : "In stock in size"} {item.options.size} · {item.options.finish} · {bike.sku}</p>
            <strong>{money(item.unit_vnd)}</strong>
            {review ? <>
              <p>{vi ? "Thêm 1 xe · Tổng số xe này trong giỏ" : "Add 1 · New quantity in cart"} {review.previous_quantity + review.quantity}</p>
              <small>{vi ? "Xác nhận trước " : "Confirm before "}{new Date(review.expires_at).toLocaleTimeString(locale)}</small>
              <Button disabled={busy} onClick={() => void run(async () => {
                await send({ confirmed: true }, "/api/chat/proposals/" + review.id + "/confirm");
                invalidate();
                setAdded(bike.sku);
                setProposal(undefined);
              })}>{vi ? "Xác nhận thêm vào giỏ" : "Confirm add to cart"}</Button>
              <Button variant="outline" disabled={busy} onClick={() => setProposal(undefined)}>{vi ? "Bỏ qua" : "Dismiss"}</Button>
            </> : added === bike.sku ? <p role="status">{vi ? "Đã thêm vào giỏ" : "Added to cart"}</p>
              : <Button disabled={busy} onClick={() => void run(async () => {
                setProposal(await send<Proposal>({ intent: "propose", sku: bike.sku, quantity: 1, thread_id: threadId }));
              })}>{vi ? "Xem lại trước khi thêm" : "Review before adding"}</Button>}
          </div>
        </article>;
      })}
    </div>}
  </section>;
}
