import { useEffect, useRef, useState } from "react";
import { ArrowUp, SquarePen, ThumbsDown, ThumbsUp, X } from "lucide-react";
import { Link, useLocation, useNavigate } from "react-router";
import { formatPrice, type Locale } from "./api";
import { readAssistant, type AssistantAction, type AssistantCard, type AssistantProposal } from "./assistant-stream";
import { AssistantTrace, correctedNote, readingQuestion, stepNames, type AnswerTrace } from "./assistant-trace";
import { BirdMark } from "./bird-mark";
import { useCart } from "./cart";
import { useChat, type ChatFilters } from "./chat-dock";
import { useStaff } from "./chat-staff";
import { Button } from "./components/ui/button";
import { Checkbox } from "./components/ui/checkbox";
import { Input } from "./components/ui/input";
import { Message, MessageContent } from "./components/ui/message";
import { NativeSelect, NativeSelectOption } from "./components/ui/native-select";
import { Textarea } from "./components/ui/textarea";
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

const chatCopy = {
  vi: {
    title: "Trợ lý AI Tori",
    privacy: "Đừng nhập tên, số điện thoại, email, địa chỉ, số giấy tờ hay thông tin thanh toán.",
    question: "Câu hỏi cho AI", ask: "Gửi câu hỏi", stop: "Dừng trả lời",
    stopped: "Đã dừng câu trả lời.", complete: "AI đã trả lời.",
    fallback: "AI chưa thể trả lời. Bạn có thể dùng bộ lọc xe hoặc hỏi nhân viên.",
    cut: "Câu trả lời ở trên bị ngắt giữa chừng nên có thể thiếu.",
    limit: "Bạn đã dùng hết số câu hỏi AI của hôm nay. AI mở lại lúc 0 giờ đêm nay, giờ Việt Nam. Bạn có thể dùng bộ lọc xe hoặc hỏi nhân viên.",
    resting: "AI đang tạm nghỉ. Bạn có thể dùng bộ lọc xe hoặc hỏi nhân viên.",
    signIn: "Phiên đăng nhập đã hết. Hãy đăng nhập lại rồi hỏi tiếp.",
    basis: "Sản phẩm AI đã tra cho câu trả lời này", filtered: "Xe khớp với bộ lọc của bạn",
    tooMany: "Đang có nhiều người hỏi cùng lúc. Hãy đợi một phút rồi hỏi lại.",
    paused: "AI đã dừng trong cuộc trò chuyện này. Hãy quay lại trang hỗ trợ.",
    share: "Gửi kèm tóm tắt này cho nhân viên", asked: "Khách hỏi", replied: "AI đã trả lời",
    summary: "Yêu cầu nhân viên giúp qua trợ lý AI.", products: "Sản phẩm đã xem", comparison: "So sánh sản phẩm",
    reasons: { product: "Cần hỏi về sản phẩm.", fit: "Cần kiểm tra cỡ xe hoặc độ tương thích.", order: "Cần trợ giúp về đơn hàng.", complaint: "Cần trao đổi với nhân viên.", other: "Chưa chọn chủ đề hỗ trợ." },
    product: "Sản phẩm", price: "Giá", stock: "Tồn kho", contact: "Hỏi giá tại cửa hàng", you: "Bạn", ai: "AI Tori",
    from: "Từ", amount: (count: number) => `Còn ${count} sản phẩm`, soldOut: "Hết hàng",
    proposal: "Kiểm tra trước khi thêm vào giỏ", confirm: "Xác nhận thêm vào giỏ", dismiss: "Bỏ qua",
    rate: "Đánh giá câu trả lời", helpful: "Hữu ích", unhelpful: "Chưa hữu ích", rated: "Cảm ơn bạn đã đánh giá.", rateFailed: "Chưa gửi được đánh giá. Vui lòng thử lại.",
    cartQuantity: "Số lượng trong giỏ sau khi xác nhận", expires: "Xác nhận trước",
    cartAdded: "Đã thêm vào giỏ.", cartFailed: "Đề xuất không còn hiệu lực. Vui lòng hỏi lại.",
    scope: "Trợ lý AI trả lời về xe, phụ kiện, cỡ, tồn kho và đơn của bạn. AI không đặt hàng, thanh toán, sửa hay hủy đơn, và không giảm giá được: việc đó hãy hỏi nhân viên.",
    fresh: "Trò chuyện mới", close: "Đóng", log: "Nội dung trò chuyện", about: "Đang hỏi về", drop: (name: string) => `Bỏ ${name} khỏi câu hỏi`,
    states: { ai: "AI", asking: "Nhắn cho nhân viên", waiting: "Đang chờ nhân viên", joined: "Nhân viên đã tham gia" },
    toStaff: "Nói với nhân viên", toAi: "Quay lại hỏi AI", end: "Kết thúc với nhân viên", staffQuestion: "Tin nhắn cho nhân viên", send: "Gửi", employee: "Nhân viên",
    hours: "Trong giờ hỗ trợ", closed: "Ngoài giờ hỗ trợ. Bạn vẫn có thể nhắn, nhân viên trả lời ngay tại đây.", next: "Mở lại", position: "Vị trí chờ",
    signInStaff: "Để nhân viên trả lời được bạn, hãy đăng nhập hoặc mở đơn hàng của bạn.", signInLink: "Đăng nhập", orderLink: "Mở đơn hàng", offline: "Đang kết nối lại…",
    sendFailed: "Chưa gửi được. Tin của bạn vẫn còn đây, hãy thử lại.", tooManyStaff: "Bạn đã gửi nhiều tin. Hãy đợi 10 phút rồi gửi lại.",
    openBike: (name: string) => `Mở ${name}`, compareBikes: (count: number) => `So sánh ${count} xe này`, applyFilters: "Xem danh sách với bộ lọc này", actions: "Mở trang liên quan",
    suggestions: ["Tìm xe đi làm dưới 16 triệu", "Cao 170 cm thì chọn cỡ xe gì?", "Đơn của tôi tới đâu rồi?"],
  },
  en: {
    title: "Tori AI assistant",
    privacy: "Do not enter names, phone numbers, email addresses, street addresses, ID numbers, or payment details.",
    question: "Question for AI", ask: "Send question", stop: "Stop answer",
    stopped: "Answer stopped.", complete: "AI replied.",
    fallback: "AI could not answer. Try the bike filter or ask staff.",
    cut: "The answer above was cut short and may be incomplete.",
    limit: "You have used all AI questions for today. AI opens again at midnight, Vietnam time. Try the bike filter or ask staff.",
    resting: "AI is taking a break. Try the bike filter or ask staff.",
    signIn: "Your sign-in has ended. Sign in again to keep asking.",
    basis: "Products AI looked up for this answer", filtered: "Bikes that match your filter",
    tooMany: "Many people are asking right now. Wait one minute and ask again.",
    paused: "AI is paused for this conversation. Return to support.",
    share: "Attach this summary for staff", asked: "Customer asked", replied: "AI replied",
    summary: "Customer requested help from staff via the AI assistant.", products: "Products viewed", comparison: "Product comparison",
    reasons: { product: "Help with a product.", fit: "Help with sizing or compatibility.", order: "Help with an order.", complaint: "The customer wants to talk to staff.", other: "No support topic was selected." },
    product: "Product", price: "Price", stock: "Stock", contact: "Ask the shop for pricing", you: "You", ai: "Tori AI",
    from: "From", amount: (count: number) => `${count} in stock`, soldOut: "Out of stock",
    proposal: "Review before adding to cart", confirm: "Confirm add to cart", dismiss: "Dismiss",
    rate: "Rate this answer", helpful: "Helpful", unhelpful: "Not helpful", rated: "Thanks for your rating.", rateFailed: "The rating was not sent. Please try again.",
    cartQuantity: "Quantity in cart after confirmation", expires: "Confirm before",
    cartAdded: "Added to cart.", cartFailed: "This proposal is no longer valid. Please ask again.",
    scope: "The AI assistant answers about bikes, gear, sizing, stock and your own orders. It cannot place, pay for, change or cancel orders, or give discounts: ask staff for those.",
    fresh: "New chat", close: "Close", log: "Conversation", about: "Asking about", drop: (name: string) => `Remove ${name} from the question`,
    states: { ai: "AI", asking: "Message staff", waiting: "Waiting for staff", joined: "Staff joined" },
    toStaff: "Talk to staff", toAi: "Back to AI", end: "End chat with staff", staffQuestion: "Message for staff", send: "Send", employee: "Staff",
    hours: "Within support hours", closed: "Outside support hours. You can still write; staff reply right here.", next: "Opens again", position: "Queue position",
    signInStaff: "Sign in or open your order so that staff can reply to you.", signInLink: "Sign in", orderLink: "Open your order", offline: "Reconnecting…",
    sendFailed: "Not sent. Your message is still here; please try again.", tooManyStaff: "You sent many messages. Wait 10 minutes, then send again.",
    openBike: (name: string) => `Open ${name}`, compareBikes: (count: number) => `Compare these ${count} bikes`, applyFilters: "See the list with these filters", actions: "Open a related page",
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

/** The end of the log, or the start of its last turn when that turn is taller than the log. */
function restingPlace(box: HTMLElement) {
  const last = [...box.querySelectorAll<HTMLElement>(":scope > .assistant-exchange")].at(-1);
  const end = box.scrollHeight - box.clientHeight;
  return last ? Math.min(end, last.offsetTop) : end;
}

type Exchange = { question: string; answer: string } & AnswerTrace;

export function AssistantChat({ locale, phone }: { locale: Locale; phone: boolean }) {
  const copy = chatCopy[locale];
  const vi = locale === "vi";
  const { invalidate } = useCart();
  const { open, full, product: viewing, filters, found: manualSummary, close, setUnread } = useChat();
  const { state } = useLocation();
  const navigate = useNavigate();
  const threadId = typeof state?.threadId === "string" ? state.threadId : undefined;
  const staff = useStaff(threadId);
  const [dropped, setDropped] = useState("");
  const product = viewing && viewing.slug !== dropped ? viewing : undefined;
  const questions = useQuestions(product?.slug, locale);
  const controller = useRef<AbortController | null>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const log = useRef<HTMLDivElement>(null);
  const nearEnd = useRef(true);
  const shown = useRef(open);
  const recent = useRef<string[]>([]);
  const [actions, setActions] = useState<AssistantAction[]>([]);
  const [draft, setDraft] = useState("");
  const [history, setHistory] = useState<Exchange[]>([]);
  const [cards, setCards] = useState<AssistantCard[]>([]);
  const [viewed, setViewed] = useState<{ slug: string; name: string }[]>([]);
  const [comparison, setComparison] = useState<AssistantCard[]>([]);
  const [proposal, setProposal] = useState<AssistantProposal>();
  const [phase, setPhase] = useState("");
  const [announcement, announce] = useState("");
  const [notice, setNotice] = useState("");
  const [staffTopic, setStaffTopic] = useState<keyof typeof copy.reasons>("other");
  const [replying, setReplying] = useState(false);
  const [sending, setSending] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [share, setShare] = useState("");
  const [cartStatus, setCartStatus] = useState("");
  const [turnId, setTurnId] = useState("");
  const [helpful, setHelpful] = useState<boolean>();
  const [rateStatus, setRateStatus] = useState("");

  useEffect(() => () => controller.current?.abort(), []);

  // A reload or another tab: the server keeps the last turns of this session.
  useEffect(() => {
    const loading = new AbortController();
    void fetch("/api/chat/history", { signal: loading.signal }).then((response) => response.ok ? response.json() : undefined)
      .then((kept?: { turns: { question: string; answer: string }[]; product_ids: string[] }) => {
        if (!kept) return;
        setHistory((current) => current.length ? current : kept.turns.map((turn) => ({ ...turn, steps: [], corrected: 0, ended: "done" })));
        recent.current = [...new Set([...recent.current, ...kept.product_ids])].slice(0, 8);
      }).catch(() => undefined); // Without the old turns the chat still works.
    return () => loading.abort();
  }, []);

  useEffect(() => {
    shown.current = open;
    if (!open || full) return;
    // A phone would cover half the sheet with its keyboard at once.
    if (phone) heading.current?.focus();
    else input.current?.focus();
  }, [open, full, phone]);

  const staffState = staff.state;
  useEffect(() => {
    if (staffState !== "ai") announce(chatCopy[locale].states[staffState]);
  }, [staffState, locale]);

  // New text moves the log only for a reader who follows it.
  useEffect(() => {
    if (nearEnd.current && log.current) log.current.scrollTop = restingPlace(log.current);
  }, [history, cards, actions, proposal, notice, staff.messages.length, open]);

  /** An offer or a card from an answer that failed must not stay on screen. */
  function clearResults() {
    setCards([]);
    setComparison([]);
    setProposal(undefined);
    setActions([]);
  }

  async function startOver() {
    controller.current?.abort();
    const response = await fetch("/api/chat/history", { method: "DELETE" }).catch(() => undefined);
    if (!response?.ok) return announce(copy.sendFailed);
    setHistory([]);
    clearResults();
    setViewed([]);
    recent.current = [];
    for (const clear of [setPhase, setNotice, setShare, setCartStatus, setTurnId, setRateStatus, announce]) clear("");
    input.current?.focus();
  }

  async function tellStaff() {
    const body = [...(!staff.thread && share === summaryKey && summaryKey ? [summaryKey] : []), draft.trim()].join("\n\n").slice(0, 2000);
    if (!draft.trim() || sending) return;
    setSending(true);
    nearEnd.current = true;
    if (await staff.send(body)) {
      setDraft("");
      setShare("");
    }
    setSending(false);
  }

  function submit() {
    if (staff.state === "ai") void ask(draft);
    else void tellStaff();
  }

  async function ask(value: string) {
    const question = value.trim();
    if (!question || controller.current || confirming) return;
    const active = new AbortController();
    controller.current = active;
    nearEnd.current = true;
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
        body: JSON.stringify({ message: question, locale, thread_id: staff.thread?.id, product_ids: [...new Set([...(product ? [product.slug] : []), ...recent.current])].slice(0, 8), filters: full ? filters.current() : undefined }),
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
        } else if (name === "actions") {
          setActions(data);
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
          if (!shown.current) setUnread(true);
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

  const path = (action: AssistantAction) => action.kind === "filters"
    ? `/bikes?${new URLSearchParams(Object.entries(action.filters).map(([name, value]) => [name, String(value)]))}`
    : action.kind === "open" ? `/bikes/${encodeURIComponent(action.bikes[0].slug)}`
      : `/compare?${new URLSearchParams(action.bikes.map(({ slug }) => ["bike", slug]))}`;
  const label = (action: AssistantAction) => action.kind === "filters" ? copy.applyFilters
    : action.kind === "open" ? copy.openBike(action.bikes[0].name) : copy.compareBikes(action.bikes.length);
  const withAi = staff.state === "ai";
  const format = new Intl.DateTimeFormat(vi ? "vi-VN" : "en-GB", { timeZone: "Asia/Ho_Chi_Minh", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

  return <section className="assistant-chat">
    <header className="assistant-head">
      <BirdMark />
      <h2 id="assistant-chat-heading" ref={heading} tabIndex={-1}>{copy.title}</h2>
      <strong className="assistant-state" data-state={staff.state}>{copy.states[staff.state]}</strong>
      {withAi && history.length > 0 && <Button variant="outline" size="icon" aria-label={copy.fresh} title={copy.fresh} disabled={replying} onClick={() => void startOver()}><SquarePen aria-hidden="true" /></Button>}
      {!full && <Button variant="outline" size="icon" aria-label={copy.close} onClick={close}><X aria-hidden="true" /></Button>}
    </header>
    <small>{copy.scope}</small>
    <p className="sr-only" aria-live="polite" aria-atomic="true">{announcement}</p>
    {/* The line above reads a finished answer once; a live log would read every sentence again. */}
    <div className="assistant-log" ref={log} role="log" aria-live={withAi ? "off" : "polite"} aria-label={copy.log} tabIndex={0}
      onScroll={({ currentTarget: box }) => { nearEnd.current = restingPlace(box) - box.scrollTop < 80; }}>
      {history.map(({ question, answer, ...trace }, index) => <div key={index} className="assistant-exchange">
        <Message align="end"><MessageContent><b>{copy.you}</b><p>{question}</p></MessageContent></Message>
        <AssistantTrace {...trace} locale={locale} />
        {answer && <Message><MessageContent><b>{copy.ai}</b><p>{answer}</p></MessageContent></Message>}
      </div>)}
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
    {!!actions.length && <div className="assistant-suggestions" role="group" aria-label={copy.actions}>
      {actions.map((action) => <Button key={action.kind} variant="outline" disabled={replying} onClick={() => { void navigate(path(action)); if (phone && !full) close(); }}>{label(action)}</Button>)}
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
    {turnId && <div className="assistant-suggestions" role="group" aria-label={copy.rate}>
      <Button variant="outline" size="icon" aria-label={copy.helpful} aria-pressed={helpful === true} onClick={() => void rate(true)}><ThumbsUp aria-hidden="true" /></Button>
      <Button variant="outline" size="icon" aria-label={copy.unhelpful} aria-pressed={helpful === false} onClick={() => void rate(false)}><ThumbsDown aria-hidden="true" /></Button>
      {rateStatus && <small role="status">{rateStatus}</small>}
    </div>}
      {staff.messages.map((message) => <div key={message.seq} className="assistant-exchange">
        <Message align={message.staff ? "start" : "end"}><MessageContent><b>{message.staff ? copy.employee : copy.you} · {format.format(new Date(message.sent_at))}</b><p>{message.body}</p></MessageContent></Message>
      </div>)}
    </div>
    {withAi ? <>
      {!history.length && <div className="assistant-suggestions">
        {suggestions.map((question) => <Button key={question} variant="outline" size="sm" disabled={confirming || notice === "bot_paused"}
          onClick={() => void ask(question)}>{question}</Button>)}
      </div>}
      {product && <div className="assistant-about"><span>{copy.about} <b>{product.name}</b></span>
        <Button variant="outline" size="icon" aria-label={copy.drop(product.name)} onClick={() => { setDropped(product.slug); input.current?.focus(); }}><X aria-hidden="true" /></Button></div>}
    </> : <div className="assistant-staff">
      {staff.trouble === "signed_out" ? <p>{copy.signInStaff} <Link to="/account/login">{copy.signInLink}</Link> · <Link to="/account/order-access">{copy.orderLink}</Link></p>
        : staff.trouble === "offline" ? <p role="status">{copy.offline}</p>
        : staff.inbox && <p>{staff.inbox.open ? copy.hours : `${copy.closed}${staff.inbox.next_open ? ` ${copy.next} ${format.format(new Date(staff.inbox.next_open))} (GMT+7).` : ""}`}
          {staff.state === "waiting" && staff.thread?.position != null && ` ${copy.position} ${staff.thread.position}.`}</p>}
      {staff.state === "asking" && staff.trouble !== "signed_out" && !!summaryKey && <>
        <label><Checkbox checked={share === summaryKey} onCheckedChange={(checked) => setShare(checked ? summaryKey : "")} />{copy.share}</label>
        <blockquote aria-label={copy.share}>{summary.map((line, index) => <p key={index}>{line}</p>)}</blockquote>
      </>}
      {!!staff.failed && <p role="alert">{staff.failed === 429 ? copy.tooManyStaff : copy.sendFailed}</p>}
    </div>}
    <form className="assistant-compose" onSubmit={(event) => { event.preventDefault(); submit(); }}>
      <div className="assistant-write"><label>{withAi ? copy.question : copy.staffQuestion}<Textarea ref={input} value={draft} rows={1} onChange={(event) => setDraft(event.target.value)}
        maxLength={withAi ? 640 : 2000} autoComplete="off" enterKeyHint="send" aria-describedby="assistant-privacy"
        onKeyDown={(event) => {
          // Enter also ends a Vietnamese syllable that is still being composed.
          if (event.key !== "Enter" || event.shiftKey || event.nativeEvent.isComposing) return;
          event.preventDefault();
          submit();
        }} /></label>
        <Button type="submit" size="icon" aria-label={withAi ? copy.ask : copy.send} disabled={!draft.trim() || (withAi ? replying || confirming || notice === "bot_paused" : sending || staff.trouble === "signed_out" || staff.operator)}><ArrowUp aria-hidden="true" /></Button></div>
      <small id="assistant-privacy">{copy.privacy}</small>
      <div className="assistant-suggestions">
        {replying && <Button type="button" variant="outline" onClick={() => { controller.current?.abort(); input.current?.focus(); }}>{copy.stop}</Button>}
        {withAi && !replying && <Button type="button" variant="outline" onClick={() => staff.talk(true)}>{copy.toStaff}</Button>}
        {(staff.state === "asking" || staff.state === "waiting") && <Button type="button" variant="outline" onClick={() => staff.talk(false)}>{copy.toAi}</Button>}
        {staff.thread && <Button type="button" variant="outline" onClick={() => void staff.end()}>{copy.end}</Button>}
      </div>
    </form>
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

/** Questions that the record of this product answers; without them the usual ones stay. */
function useQuestions(slug: string | undefined, locale: Locale) {
  const [result, setResult] = useState<{ key: string; questions: string[] }>();
  const key = `${locale}:${slug}`;
  useEffect(() => {
    if (!slug) return;
    const controller = new AbortController();
    void fetch(`/api/chat/questions/${encodeURIComponent(slug)}?locale=${locale}`, { signal: controller.signal })
      .then((response) => response.ok ? response.json() : []).then((questions) => setResult({ key, questions }), () => undefined);
    return () => controller.abort();
  }, [key, slug, locale]);
  return result?.key === key && result.questions.length ? result.questions : undefined;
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
  const { filters, setFound: setShoppingChat } = useChat();

  function getFilters(): ChatFilters | undefined {
    if (!filter.current) return;
    const values = new FormData(filter.current);
    const style = String(values.get("style") || "city");
    const size = String(values.get("size") || "M").trim();
    const budget_vnd = Number(values.get("budget") || Number.MAX_SAFE_INTEGER);
    if (size && Number.isSafeInteger(budget_vnd) && budget_vnd > 0) return { locale, style, size, budget_vnd };
  }

  useEffect(() => {
    filters.current = getFilters;
    return () => {
      filters.current = () => undefined;
      setShoppingChat([]);
    };
  }, [locale]);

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
