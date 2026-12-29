import { createContext, memo, useContext, useEffect, useRef, useState, useSyncExternalStore, type MouseEvent, type ReactNode, type RefObject } from "react";
import { Dialog } from "@base-ui/react/dialog";
import { ArrowUp, Headset, Square, SquarePen, ThumbsDown, ThumbsUp, X } from "lucide-react";
import { Link, useMatch } from "react-router";
import { formatPrice, shopTime, type Locale } from "./api";
import { RecallWarning } from "./recall";
import { readAssistant, type AssistantCard, type AssistantProposal } from "./assistant-stream";
import { mainFacts } from "./bike-facts";
import { BirdMark } from "./bird-mark";
import { useCart } from "./cart";
import { Button } from "./components/ui/button";
import { Checkbox } from "./components/ui/checkbox";
import { Textarea } from "./components/ui/textarea";
import { ProductPhoto } from "./media";
import { optionText } from "./variant-choices";
import "./chat.css";
import { extraPart } from "./lazy-page";

// After the chat itself: only some browsers can use it.
const VoiceInput = extraPart(async () => (await import("./voice-input")).VoiceInput);

const words = {
  vi: {
    open: "Trò chuyện với Tori", title: "Trợ lý AI của Tori", close: "Đóng khung chat", fresh: "Chat mới",
    hello: "Bạn cần tìm xe, chọn cỡ, hỏi giá, phí giao hay sửa xe? Mình đọc dữ liệu của cửa hàng rồi trả lời ngay.",
    kept: "Cửa hàng có thể xem lại câu mình trả lời chưa tốt để dạy mình trả lời đúng hơn. Câu đó bị xóa sau 90 ngày.",
    privacy: "AI có thể sai. Đừng nhập tên, số điện thoại, email, địa chỉ, số giấy tờ hay thông tin thanh toán.",
    log: "Cuộc trò chuyện", question: "Câu hỏi cho AI", hint: "Nhắn cho Tori…", ask: "Gửi câu hỏi", stop: "Dừng trả lời", again: "Hỏi lại",
    ideas: ["Xe đi làm dưới 20 triệu", "Bé 7 tuổi nên đi xe nào?", "Mình cao 1m70 thì đi cỡ nào?", "Ship về Cần Thơ bao nhiêu?", "Mua rồi đổi trả thế nào?"],
    waiting: "Đang đọc dữ liệu của cửa hàng…", reading: "Đang xem: ", read: "Đã xem: ",
    tools: {
      search_products: "Đang tìm trong danh mục…", get_products: "Đang mở thông số…", read_answers: "Đang mở quy định của cửa hàng…",
      get_my_orders: "Đang xem đơn của bạn…", check_part_fit: "Đang kiểm tra độ tương thích…", propose_cart_item: "Đang chuẩn bị giỏ hàng…",
    } as Record<string, string>,
    stopped: "Đã dừng câu trả lời.", complete: "AI đã trả lời.",
    fallback: "AI chưa thể trả lời. Bạn có thể dùng bộ lọc xe hoặc hỏi nhân viên.", filter: "Mở bộ lọc xe",
    cut: "Câu trả lời bị ngắt giữa chừng. Bạn có thể hỏi lại hoặc hỏi nhân viên.",
    busy: "AI đang bận.", ready: "Đây là câu trả lời có sẵn gần nhất của cửa hàng.",
    tooMany: "Đang có nhiều người hỏi cùng lúc. Hãy đợi một phút rồi hỏi lại.",
    paused: "Nhân viên đang trả lời cuộc trò chuyện này, nên AI tạm dừng.",
    limits: {
      turn_limit: "Hôm nay bạn đã dùng hết lượt hỏi AI. Mai bạn hỏi tiếp nhé, còn bây giờ hãy dùng bộ lọc xe hoặc hỏi nhân viên.",
      address_limit: "Hôm nay mạng bạn đang dùng đã hết lượt hỏi AI. Mai bạn hỏi tiếp nhé, còn bây giờ hãy dùng bộ lọc xe hoặc hỏi nhân viên.",
      budget: "AI đang tạm nghỉ vì đã dùng hết hạn mức. Bạn vẫn có thể dùng bộ lọc xe hoặc hỏi nhân viên.",
      no_model: "Trợ lý AI đang tắt, cửa hàng trả lời bằng các câu có sẵn.",
      disabled: "Trợ lý AI đang tắt, cửa hàng trả lời bằng các câu có sẵn.",
    } as Record<string, string>,
    unmatched: "Chưa có câu nào khớp với câu hỏi này, bạn hãy dùng bộ lọc xe hoặc hỏi nhân viên.",
    staff: "Trò chuyện với nhân viên", share: "Gửi kèm tóm tắt này cho nhân viên", asked: "Khách hỏi", replied: "AI đã trả lời",
    summary: "Yêu cầu nhân viên giúp qua trợ lý AI.",
    reasons: {
      product: "Cần hỏi về sản phẩm.", fit: "Cần kiểm tra cỡ xe hoặc độ tương thích.", order: "Cần trợ giúp về đơn hàng.",
      complaint: "Cần trao đổi với nhân viên.", other: "Chưa chọn chủ đề hỗ trợ.",
    } as Record<string, string>,
    products: "Sản phẩm đã xem", comparison: "So sánh sản phẩm", compare: "Xem bảng so sánh đầy đủ", product: "Sản phẩm", price: "Giá", stock: "Tồn kho",
    from: "Từ", contact: "Hỏi giá tại cửa hàng", left: (count: number) => count > 0 ? `Còn ${count}` : "Hết hàng",
    proposal: "Kiểm tra trước khi thêm vào giỏ", total: "Số lượng trong giỏ sau khi xác nhận", expires: "Xác nhận trước",
    confirm: "Xác nhận thêm vào giỏ", dismiss: "Bỏ qua", added: "Đã thêm vào giỏ.", cart: "Xem giỏ hàng",
    failed: "Đề xuất không còn hiệu lực. Vui lòng hỏi lại.",
    rate: "Đánh giá câu trả lời", helpful: "Hữu ích", unhelpful: "Chưa hữu ích",
    thanks: "Cảm ơn bạn đã đánh giá.", unrated: "Chưa gửi được đánh giá. Vui lòng thử lại.",
    about: "Hỏi AI Tori về sản phẩm này", aboutLead: "Chọn một câu hỏi hoặc tự viết câu của bạn.", own: "Viết câu hỏi",
  },
  en: {
    open: "Chat with Tori", title: "Tori AI assistant", close: "Close chat", fresh: "New chat",
    hello: "Looking for a bike, your size, a price, delivery or a repair? I read the shop's data and answer right away.",
    kept: "The shop may review a question I did not answer well, to teach me a better answer. That question is deleted after 90 days.",
    privacy: "AI can be wrong. Do not enter names, phone numbers, email addresses, street addresses, ID numbers, or payment details.",
    log: "Conversation", question: "Question for AI", hint: "Message Tori…", ask: "Send question", stop: "Stop answer", again: "Ask again",
    ideas: ["Commuter bikes under 20 million VND", "Which bike suits a 7-year-old?", "What size should I try at 170 cm?", "How much is delivery to Cần Thơ?", "How do I return something?"],
    waiting: "Reading the shop's data…", reading: "Looking at: ", read: "Looked at: ",
    tools: {
      search_products: "Searching the catalogue…", get_products: "Opening the specifications…", read_answers: "Opening the shop's rules…",
      get_my_orders: "Looking at your orders…", check_part_fit: "Checking whether it fits…", propose_cart_item: "Preparing your cart…",
    } as Record<string, string>,
    stopped: "Answer stopped.", complete: "AI replied.",
    fallback: "AI could not answer. Try the bike filter or ask staff.", filter: "Open the bike filter",
    cut: "The answer was cut off. Ask again or ask staff.",
    busy: "The AI is busy.", ready: "This is the closest answer that the shop has ready.",
    tooMany: "Many people are asking right now. Wait one minute and ask again.",
    paused: "A team member is answering this conversation, so the AI is paused.",
    limits: {
      turn_limit: "You have used all your AI questions for today. Ask again tomorrow. For now, try the bike filter or ask staff.",
      address_limit: "The network you are on has used all its AI questions for today. Ask again tomorrow. For now, try the bike filter or ask staff.",
      budget: "The AI is taking a break because it has reached its usage limit. You can still use the bike filter or ask staff.",
      no_model: "The AI assistant is off, so the shop shows its stored answers.",
      disabled: "The AI assistant is off, so the shop shows its stored answers.",
    } as Record<string, string>,
    unmatched: "None matches this question yet, so try the bike filter or ask staff.",
    staff: "Talk to staff", share: "Attach this summary for staff", asked: "Customer asked", replied: "AI replied",
    summary: "Customer requested help from staff via the AI assistant.",
    reasons: {
      product: "Help with a product.", fit: "Help with sizing or compatibility.", order: "Help with an order.",
      complaint: "The customer wants to talk to staff.", other: "No support topic was selected.",
    } as Record<string, string>,
    products: "Products viewed", comparison: "Product comparison", compare: "See the full comparison", product: "Product", price: "Price", stock: "Stock",
    from: "From", contact: "Ask the shop for pricing", left: (count: number) => count > 0 ? `${count} in stock` : "Out of stock",
    proposal: "Review before adding to cart", total: "Quantity in cart after confirmation", expires: "Confirm before",
    confirm: "Confirm add to cart", dismiss: "Dismiss", added: "Added to cart.", cart: "View cart",
    failed: "This proposal is no longer valid. Please ask again.",
    rate: "Rate this answer", helpful: "Helpful", unhelpful: "Not helpful",
    thanks: "Thanks for your rating.", unrated: "The rating was not sent. Please try again.",
    about: "Ask Tori AI about this product", aboutLead: "Pick a question or write your own.", own: "Write a question",
  },
};

/** Why there is no answer of the AI. */
function why(copy: typeof words.vi, notice = "", cut = false) {
  if (notice === "bot_paused") return copy.paused;
  if (notice === "too_many") return copy.tooMany;
  if (notice === "no_model" || notice === "disabled") return `${copy.limits[notice]} ${copy.unmatched}`;
  return copy.limits[notice] ?? (cut ? copy.cut : copy.fallback);
}

type Turn = {
  key: number;
  question: string;
  text: string[]; // Whole sentences. One that ends a line keeps its line end.
  sources: string[];
  cards: AssistantCard[];
  comparison: AssistantCard[];
  proposal?: AssistantProposal;
  cart?: "added" | "failed";
  handover?: string;
  notice?: string;
  cut?: boolean; // It stopped in the middle, so the words are not a whole answer.
  proof?: string; // The server knows by this whose talk it is.
  id?: string; // Set when the answer can be rated.
  rating?: "helpful" | "unhelpful" | "failed";
  state: "asking" | "done" | "stopped" | "failed";
};
type Talk = { turns: Turn[]; recent: string[] };
export type Filters = { locale: Locale; style: string; size: string; budget_vnd: number };
type With = { locale: Locale; threadId?: string; filters?: Filters; instead?: number };

const store = "tori-talk";
const kept = 20;
const limit = 640; // Characters in one question.

function saved(): Talk {
  try {
    const talk = JSON.parse(sessionStorage.getItem(store) ?? "") as Talk;
    // A question that was still waiting when the page closed can be asked again.
    return { ...talk, turns: talk.turns.map((turn) => turn.state === "asking" ? { ...turn, state: "failed" } : turn) };
  } catch {
    return { turns: [], recent: [] };
  }
}

/** When the words of each new sentence start to show, and how fast they follow each other. */
type Flow = { turn: number; starts: { wait: number; pace: number }[] };

function useChatState() {
  const { invalidate } = useCart();
  const bike = useMatch("/bikes/:slug");
  const gear = useMatch("/gear/:slug");
  const viewing = (bike ?? gear)?.params.slug;
  const [talk, setTalk] = useState(saved);
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState("");
  const [status, setStatus] = useState("");
  const [announcement, announce] = useState("");
  const [flow, setFlow] = useState<Flow>();
  const [confirming, setConfirming] = useState(false);
  const controller = useRef<AbortController | null>(null);
  const { turns } = talk;
  const busy = turns.at(-1)?.state === "asking";

  useEffect(() => sessionStorage.setItem(store, JSON.stringify(talk)), [talk]);

  // The tab outlives a sign-in: somebody else may be here now.
  useEffect(() => {
    const proof = turns.findLast((turn) => turn.proof)?.proof;
    if (proof) void fetch(`/api/chat/turns/${proof}`).then((response) => { if (response.status === 404) forget(false); }, () => undefined);
  }, []);

  function change(at: number, news: Partial<Turn> | ((turn: Turn) => Partial<Turn>)) {
    setTalk((old) => ({
      ...old,
      turns: old.turns.map((turn, index) => index === at ? { ...turn, ...(typeof news === "function" ? news(turn) : news) } : turn),
    }));
  }

  /** instead: the turn that failed and is asked again. */
  async function ask(question: string, { locale, threadId, filters, instead }: With) {
    const message = question.trim();
    if (!message || controller.current || confirming) return;
    const copy = words[locale];
    const active = controller.current = new AbortController();
    const before = turns.filter((_, index) => index !== instead).slice(-kept);
    const at = before.length;
    setTalk((old) => ({ ...old, turns: [...before, { key: Date.now(), question: message, text: [], sources: [], cards: [], comparison: [], state: "asking" }] }));
    setFlow(undefined);
    setStatus(copy.waiting);
    announce(copy.waiting);
    const answer: string[] = [];
    let cut = false;
    let notice: string | undefined;
    const starts: Flow["starts"] = [];
    let free = 0; // When the words so far have all shown.
    const deadline = window.setTimeout(() => active.abort("timeout"), 30_000); // The server stops at 20 s.
    const nothing = { cards: [], comparison: [], proposal: undefined };
    try {
      const response = await fetch("/api/chat/stream", {
        method: "POST", signal: active.signal,
        headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
        body: JSON.stringify({
          message, locale, thread_id: threadId, filters, viewing,
          product_ids: [...new Set([...(viewing ? [viewing] : []), ...talk.recent])].slice(0, 8),
        }),
      });
      await readAssistant(response, ({ name, data }) => {
        if (active.signal.aborted) return;
        if (name === "status") {
          const { sources = [], tool } = data;
          if (sources.length || tool) setStatus(tool ? copy.tools[tool] ?? copy.waiting : copy.reading + sources.join(", "));
        } else if (name === "text") {
          const now = performance.now();
          const count = data.split(/\s+/).length;
          // A steady stream that is never far behind what the server has sent.
          const pace = Math.max(9, Math.min(28, (900 - Math.max(0, free - now)) / count));
          starts.push({ wait: Math.max(0, free - now), pace });
          free = Math.max(free, now) + count * pace;
          answer.push(data);
          setFlow({ turn: at, starts: [...starts] });
          change(at, { text: [...answer] });
        } else if (name === "cards") {
          change(at, (turn) => data.comparison ? { comparison: data.items } : { cards: [...turn.cards, ...data.items] });
        } else if (name === "proposal") {
          change(at, { proposal: data });
        } else if (name === "notice") {
          if (data.code !== "handover") cut = !!answer.length;
          if (data.code !== "handover") notice = data.code;
          change(at, data.code === "handover" ? { handover: data.reason ?? "other" } : { ...nothing, notice: data.code, cut });
        } else if (name === "done") {
          setTalk((old) => ({ ...old, recent: [...new Set([...data.product_ids, ...old.recent])].slice(0, 8) }));
          const failed = data.mode === "fallback" && (cut || !answer.length);
          change(at, { state: failed ? "failed" : "done", sources: data.sources, proof: data.turn_id, id: data.mode === "fallback" ? undefined : data.turn_id });
          const ready = notice && `${copy.limits[notice] ?? copy.busy} ${copy.ready}`;
          announce(notice === "bot_paused" || failed ? why(copy, notice, cut) : [ready ?? copy.complete, ...answer].join(" ").trim());
        }
      });
      if (active.signal.aborted) throw new Error("stopped");
    } catch (error) {
      if (active.signal.aborted && active.signal.reason !== "timeout") {
        change(at, { ...nothing, state: "stopped" });
        announce(copy.stopped);
      } else {
        const code = error instanceof Error ? error.message : "assistant_unavailable";
        setStatus(why(copy, code));
        announce(why(copy, code));
        // This refusal comes before the stream, so the matching bikes are asked for here.
        const cards = code === "too_many" && filters ? await matching(filters, active.signal).catch(() => []) : [];
        // Another chat may have begun while this one waited.
        if (controller.current === active) change(at, { ...nothing, notice: code, text: [], cards, state: "failed" });
      }
    } finally {
      window.clearTimeout(deadline);
      if (controller.current === active) controller.current = null;
    }
  }

  async function confirm(at: number, id: string) {
    setConfirming(true);
    const response = await post(`proposals/${id}/confirm`, { confirmed: true });
    if (response?.ok) invalidate();
    change(at, { proposal: undefined, cart: response?.ok ? "added" : "failed" });
    setConfirming(false);
  }

  async function rate(at: number, id: string, helpful: boolean) {
    const response = await post(`turns/${id}/rating`, { helpful });
    change(at, { rating: !response?.ok ? "failed" : helpful ? "helpful" : "unhelpful" });
  }

  /** A new talk, here and in the memory of the server. */
  function forget(everywhere = true) {
    controller.current?.abort();
    controller.current = null;
    setTalk({ turns: [], recent: [] });
    setDraft("");
    announce("");
    if (everywhere) void fetch("/api/chat/history", { method: "DELETE" }).catch(() => undefined);
  }

  return {
    turns, busy, confirming, status, announcement, announce, flow, viewing, open, setOpen, draft, setDraft, ask, confirm, rate, forget,
    stop: () => controller.current?.abort(),
    dismiss: (at: number) => change(at, { proposal: undefined }),
  };
}

async function matching(filters: Filters, signal: AbortSignal): Promise<AssistantCard[]> {
  const response = await fetch("/api/recommendations", {
    method: "POST", signal, headers: { "Content-Type": "application/json" }, body: JSON.stringify(filters),
  });
  if (!response.ok) return [];
  const bikes: { slug: string; name: string; poster_path: string | null; unit_vnd: number }[] = await response.json();
  // The filter lists every colour, the cheapest first; a card stands for the bike.
  return bikes.filter(({ slug }, at) => bikes.findIndex((bike) => bike.slug === slug) === at).slice(0, 8).map((bike) => ({
    slug: bike.slug, kind: "bike", category: filters.style, name: bike.name, poster_path: bike.poster_path, from_price_vnd: bike.unit_vnd, available: null,
  }));
}

const post = (path: string, body: object) => fetch("/api/chat/" + path, {
  method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
}).catch(() => undefined);

const ChatContext = createContext<ReturnType<typeof useChatState> | null>(null);

/** One talk for the whole shop: an answer goes on while the visitor opens another page. */
export function ChatProvider({ children }: { children: ReactNode }) {
  return <ChatContext.Provider value={useChatState()}>{children}</ChatContext.Provider>;
}

export function useChat() {
  const chat = useContext(ChatContext);
  if (!chat) throw new Error("Chat provider is missing");
  return chat;
}

/** The questions that the record of a product answers. */
function useQuestions(locale: Locale, slug?: string) {
  const [found, setFound] = useState<{ slug: string; questions: string[] }>();
  useEffect(() => {
    if (!slug) return;
    const controller = new AbortController();
    // Without suggestions the question box still works.
    void fetch(`/api/chat/questions/${encodeURIComponent(slug)}?locale=${locale}`, { signal: controller.signal })
      .then((response) => response.ok ? response.json() : []).then((questions: string[]) => setFound({ slug, questions }), () => undefined);
    return () => controller.abort();
  }, [locale, slug]);
  return found?.slug === slug ? found?.questions ?? [] : [];
}

/** An answer in paragraphs and lists. With starts, its words surface one after another, which
 *  the browser does alone: see chat.css. */
const Words = memo(function Words({ text, starts }: { text: string[]; starts?: Flow["starts"] }) {
  const lines: ReactNode[][] = [[]];
  const listed: boolean[] = [];
  text.forEach((sentence, at) => {
    const start = starts?.[at];
    const said = sentence.trim();
    const item = !lines.at(-1)!.length && /^[-•]\s/.test(said);
    if (!lines.at(-1)!.length) listed.push(item);
    const plain = item ? said.replace(/^[-•]\s+/, "") : said;
    lines.at(-1)!.push(start ? plain.split(/\s+/).map((word, index) => <span key={`${at}:${index}`}
      style={{ animationDelay: `${Math.round(start.wait + index * start.pace)}ms` }}>{word} </span>) : plain + " ");
    if (sentence.endsWith("\n")) lines.push([]);
  });
  const blocks: { list: boolean; lines: ReactNode[][] }[] = [];
  lines.filter((line) => line.length).forEach((line, index) => {
    if (!listed[index] || !blocks.at(-1)?.list) blocks.push({ list: listed[index], lines: [] });
    blocks.at(-1)!.lines.push(line);
  });
  return <div className="chat-text">{blocks.map(({ list, lines: rows }, at) => list
    ? <ul key={at}>{rows.map((line, index) => <li key={index}>{line}</li>)}</ul> : <p key={at}>{rows[0]}</p>)}</div>;
});

function Goods({ cards, locale }: { cards: AssistantCard[]; locale: Locale }) {
  const copy = words[locale];
  return <ul className="chat-goods" aria-label={copy.products}>
    {cards.map((item) => <li key={item.slug}>
      <ProductPhoto slug={item.slug} path={item.poster_path} name={item.name} locale={locale} sizes="5rem" loading="lazy" />
      <div>
        <Link to={pageOf(item)}>{item.name}</Link>
        <p>{priceOf(item, locale)}{item.available !== null && <small>{copy.left(item.available)}</small>}</p>
      </div>
    </li>)}
  </ul>;
}

const pageOf = (item: AssistantCard) => `${item.kind === "bike" ? "/bikes/" : "/gear/"}${item.slug}`;
const priceOf = (item: AssistantCard, locale: Locale) => item.from_price_vnd === null
  ? words[locale].contact : `${words[locale].from} ${formatPrice(item.from_price_vnd, locale, "VND")}`;

function Comparison({ items, locale }: { items: AssistantCard[]; locale: Locale }) {
  const copy = words[locale];
  const facts = items.map(({ specs, kind }) => new Map(mainFacts(specs, kind !== "bike", locale)));
  const labels = [...new Set(facts.flatMap((one) => [...one.keys()]))];
  return <div className="chat-comparison" tabIndex={0} role="region" aria-label={copy.comparison}>
    <table>
      <caption>{copy.comparison}</caption>
      <thead><tr><th scope="col">{copy.product}</th>{items.map((item) => <th scope="col" key={item.slug}><Link to={pageOf(item)}>{item.name}</Link></th>)}</tr></thead>
      <tbody>
        <tr><th scope="row">{copy.price}</th>{items.map((item) => <td key={item.slug}>{priceOf(item, locale)}</td>)}</tr>
        <tr><th scope="row">{copy.stock}</th>{items.map((item) => <td key={item.slug}>{item.available === null ? "—" : copy.left(item.available)}</td>)}</tr>
        {labels.map((label) => <tr key={label}><th scope="row">{label}</th>{facts.map((one, index) => <td key={items[index].slug}><span title={one.get(label)}>{one.get(label) ?? "—"}</span></td>)}</tr>)}
      </tbody>
    </table>
    {items.every(({ kind }) => kind === "bike") && <Link className="link" to={`/compare?${items.map(({ slug }) => `bike=${encodeURIComponent(slug)}`).join("&")}`}>{copy.compare}</Link>}
  </div>;
}

/** The way to a person. What the visitor said goes along only when they tick the box. */
export function Handover({ summary, locale, threadId }: { summary: string[]; locale: Locale; threadId?: string }) {
  const copy = words[locale];
  const key = summary.join("\n");
  const [share, setShare] = useState("");
  return <div className="chat-handover">
    {!!key && <>
      <label><Checkbox checked={share === key} onCheckedChange={(checked) => setShare(checked ? key : "")} />{copy.share}</label>
      <blockquote aria-label={copy.share}>{summary.map((line, index) => <p key={index}>{line}</p>)}</blockquote>
    </>}
    <Link className="button" to="/support" state={{ threadId, ...(key && share === key ? { shoppingChat: summary } : {}) }}><Headset aria-hidden="true" />{copy.staff}</Link>
  </div>;
}

export function Talk({ locale, threadId, getFilters, chosen = [], input }: {
  locale: Locale;
  threadId?: string;
  getFilters?: () => Filters | undefined;
  chosen?: string[]; // What the bike filter has found: the staff may need it, too.
  input?: RefObject<HTMLTextAreaElement | null>;
}) {
  const copy = words[locale];
  const chat = useChat();
  const { turns, busy, flow, viewing, draft, setDraft } = chat;
  const questions = useQuestions(locale, turns.length ? undefined : viewing);
  const log = useRef<HTMLDivElement>(null);
  const newest = turns.at(-1);
  const paused = newest?.notice === "bot_paused";
  const shown = newest?.key;

  useEffect(() => {
    const last = log.current?.lastElementChild;
    if (shown && last instanceof HTMLElement) log.current!.scrollTop = last.offsetTop;
  }, [shown]);

  function ask(question: string, instead?: number) {
    // The button they pressed may be gone now. This keeps their place without a phone's keyboard.
    if (document.activeElement instanceof HTMLButtonElement) log.current?.focus({ preventScroll: true });
    void chat.ask(question, { locale, threadId, filters: getFilters?.(), instead });
  }

  function write() {
    if (busy || paused || !draft.trim()) return;
    ask(draft);
    setDraft("");
  }

  // The visitor's own last two questions, not a paraphrase: a request for staff alone says little.
  const names = [...new Set(turns.toReversed().flatMap((turn) => [...turn.cards, ...turn.comparison]).map((item) => item.name))].slice(0, 4);
  const replied = turns.findLast(({ text }) => text.length)?.text.map((sentence) => sentence.trim()).join(" ");
  const summary = turns.length ? [
    `${copy.summary} ${copy.reasons[newest?.handover ?? "other"] ?? copy.reasons.other}`,
    ...(names.length ? [`${copy.products}: ${names.join(" · ")}`] : []),
    `${copy.asked}: ${turns.slice(-2).map(({ question }) => `“${question}”`).join(" → ")}`,
    ...(replied ? [`${copy.replied}: ${replied.length > 300 ? `${replied.slice(0, 300)}…` : replied}`] : []),
    ...chosen,
  ] : chosen;

  return <div className="chat">
    <div className="chat-log" ref={log} role="log" aria-live="off" aria-label={copy.log} tabIndex={0}>
      {!turns.length && <div className="chat-hello">
        <BirdMark />
        <p>{copy.hello}</p>
        <ul className="chat-choices">{(questions.length ? questions : copy.ideas).map((idea) => <li key={idea}>
          <Button variant="outline" onClick={() => ask(idea)}>{idea}</Button>
        </li>)}</ul>
        <small>{copy.kept}</small>
      </div>}
      {turns.map((turn, index) => {
        const last = index === turns.length - 1;
        const starts = flow?.turn === index ? flow.starts : undefined;
        const { id, proposal } = turn;
        return <section key={turn.key} className="chat-turn">
          <p className="chat-question">{turn.question}</p>
          <div className="chat-answer" data-flowing={!!starts} data-waiting={turn.state === "asking" && !turn.text.length} aria-busy={turn.state === "asking"}>
            <BirdMark />
            <div>
              {turn.state === "asking" && !turn.text.length && <p className="chat-status">{chat.status}</p>}
              {!!turn.text.length && turn.notice && !turn.cut && <small>{copy.limits[turn.notice] ?? copy.busy} {copy.ready}</small>}
              {!!turn.text.length && <Words text={turn.text} starts={starts} />}
              {turn.comparison.length > 1 && turn.state !== "asking" && <Comparison items={turn.comparison} locale={locale} />}
              {!!turn.cards.length && <Goods cards={turn.cards} locale={locale} />}
              {proposal && <div className="chat-proposal">
                <strong>{copy.proposal}</strong>
                <p>{[proposal.name, optionText(proposal.options, locale)].filter(Boolean).join(", ")}</p>
                <p>{proposal.quantity} × {formatPrice(proposal.unit_vnd, locale, "VND")}</p>
                <p>{copy.total}: {proposal.previous_quantity + proposal.quantity}</p>
                <RecallWarning slug={proposal.slug} locale={locale} />
                <small>{copy.expires} {shopTime(proposal.expires_at, locale)}</small>
                <div className="chat-choices">
                  <Button disabled={chat.confirming || busy} onClick={() => void chat.confirm(index, proposal.id)}>{copy.confirm}</Button>
                  <Button variant="outline" disabled={chat.confirming} onClick={() => chat.dismiss(index)}>{copy.dismiss}</Button>
                </div>
              </div>}
              {turn.cart && <p role="status">{copy[turn.cart]} {turn.cart === "added" && <Link to="/cart">{copy.cart}</Link>}</p>}
              {turn.state === "stopped" && <p className="chat-status">{copy.stopped}</p>}
              {turn.state === "failed" && <p role="alert">{why(copy, turn.notice, turn.cut)}</p>}
              {turn.state === "failed" && last && !paused && <div className="chat-choices">
                {!copy.limits[turn.notice ?? ""] && <Button variant="outline" onClick={() => ask(turn.question, index)}>{copy.again}</Button>}
                {turn.notice !== "too_many" && !getFilters && <Link className="button" to="/assistant">{copy.filter}</Link>}
              </div>}
              {turn.state === "done" && !!turn.sources.length && <small className="chat-late">{copy.read}{turn.sources.join(", ")}</small>}
              {id && <div className="chat-rating chat-late" role="group" aria-label={copy.rate}>
                <Button variant="ghost" aria-label={copy.helpful} title={copy.helpful} aria-pressed={turn.rating === "helpful"} onClick={() => void chat.rate(index, id, true)}><ThumbsUp aria-hidden="true" /></Button>
                <Button variant="ghost" aria-label={copy.unhelpful} title={copy.unhelpful} aria-pressed={turn.rating === "unhelpful"} onClick={() => void chat.rate(index, id, false)}><ThumbsDown aria-hidden="true" /></Button>
                {turn.rating && <small role="status">{turn.rating === "failed" ? copy.unrated : copy.thanks}</small>}
              </div>}
              {last && !busy && (turn.handover || turn.state === "failed"
                ? <Handover summary={summary} locale={locale} threadId={threadId} />
                // The panel has this link in its header; the page has it here.
                : getFilters && <Link className="link chat-late" to="/support" state={{ threadId }}>{copy.staff}</Link>)}
            </div>
          </div>
        </section>;
      })}
    </div>
    <form className="chat-form" onSubmit={(event) => { event.preventDefault(); write(); }}>
      <Textarea ref={input} aria-label={copy.question} placeholder={copy.hint} rows={1} maxLength={limit} enterKeyHint="send" value={draft}
        aria-describedby="chat-privacy"
        onChange={(event) => setDraft(event.target.value)}
        onKeyDown={(event) => {
          // While a Vietnamese keyboard is composing, Enter picks the word.
          if (event.key !== "Enter" || event.shiftKey || event.nativeEvent.isComposing) return;
          event.preventDefault();
          write();
        }} />
      <VoiceInput locale={locale} draft={draft} setDraft={setDraft} limit={limit} question={shown} announce={chat.announce} />
      {busy ? <Button type="button" aria-label={copy.stop} title={copy.stop} onClick={(event) => { chat.stop(); event.currentTarget.form?.querySelector("textarea")?.focus(); }}><Square aria-hidden="true" /></Button>
        : <Button type="submit" aria-label={copy.ask} title={copy.ask} disabled={paused || chat.confirming || !draft.trim()}><ArrowUp aria-hidden="true" /></Button>}
    </form>
    <small className="chat-privacy" id="chat-privacy">{copy.privacy}</small>
    <p className="sr-only" aria-live="polite" aria-atomic="true">{chat.announcement}</p>
  </div>;
}

export function NewChat({ locale }: { locale: Locale }) {
  const { turns, forget } = useChat();
  const label = words[locale].fresh;
  return !!turns.length && <Button variant="ghost" className="chat-fresh" aria-label={label} title={label} onClick={() => forget()}><SquarePen aria-hidden="true" /></Button>;
}

const narrow = "(max-width: 720px)"; // As in chat.css: here the panel covers the page.
function watchWidth(changed: () => void) {
  const query = matchMedia(narrow);
  query.addEventListener("change", changed);
  return () => query.removeEventListener("change", changed);
}

/** The bird in the corner of every shop page. Its panel stays open while browsing. */
export function ChatDock({ locale }: { locale: Locale }) {
  const copy = words[locale];
  const { open, setOpen } = useChat();
  const input = useRef<HTMLTextAreaElement>(null);
  const covers = useSyncExternalStore(watchWidth, () => matchMedia(narrow).matches);
  if (useMatch("/assistant")) return null;

  /** On a phone the panel covers the page that a link in it opens. */
  function follow({ target }: MouseEvent) {
    const link = (target as Element).closest("a");
    if (link && (link.pathname === "/support" || covers)) setOpen(false);
  }

  return <Dialog.Root open={open} onOpenChange={setOpen} modal={covers} disablePointerDismissal>
    <Dialog.Trigger className="chat-open" aria-label={copy.open}><BirdMark /></Dialog.Trigger>
    <Dialog.Portal>
      <Dialog.Popup className="chat-panel" onClick={follow} initialFocus={(type) => type === "touch" ? true : input.current}>
        {/* Not a <header>: the page has its banner already. */}
        <div>
          <BirdMark />
          <Dialog.Title>{copy.title}</Dialog.Title>
          <NewChat locale={locale} />
          <Link to="/support" aria-label={copy.staff} title={copy.staff}><Headset aria-hidden="true" /></Link>
          <Dialog.Close aria-label={copy.close} title={copy.close}><X aria-hidden="true" /></Dialog.Close>
        </div>
        <Talk locale={locale} input={input} />
      </Dialog.Popup>
    </Dialog.Portal>
  </Dialog.Root>;
}

/** On the page of a product: what its record can answer, one tap away. */
export function ProductQuestions({ locale, slug }: { locale: Locale; slug: string }) {
  const copy = words[locale];
  const { ask, busy, setOpen } = useChat();
  const questions = useQuestions(locale, slug);
  return <section className="chat-about" aria-labelledby="chat-about-heading">
    <BirdMark />
    <div>
      <h2 id="chat-about-heading">{copy.about}</h2>
      <p>{copy.aboutLead}</p>
      <ul className="chat-choices">
        {questions.map((question) => <li key={question}><Button variant="outline" disabled={busy} onClick={() => { setOpen(true); void ask(question, { locale }); }}>{question}</Button></li>)}
        <li><Button onClick={() => setOpen(true)}>{copy.own}</Button></li>
      </ul>
    </div>
  </section>;
}
