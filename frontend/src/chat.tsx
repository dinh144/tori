import { createContext, Suspense, useCallback, useContext, useEffect, useRef, useState, useSyncExternalStore, type MouseEvent, type ReactNode } from "react";
import { Dialog } from "@base-ui/react/dialog";
import { Headset, SquarePen, X } from "lucide-react";
import { Link, useMatch } from "react-router";
import type { Locale } from "./api";
import { readAssistant, type AssistantCard, type AssistantProposal } from "./assistant-stream";
import { BirdMark } from "./bird-mark";
import { playShopSound } from "./shop-sound";
import { useCart } from "./cart";
import { Button } from "./components/ui/button";
import "./chat.css";
import { lazyPage } from "./lazy-page";

const DockTalk = lazyPage(async () => (await import("./chat-talk")).Talk);
const ShopTools = lazyPage<import("./chat-shop-tools").ShopToolsProps>(async () => {
  try {
    return (await import("./chat-shop-tools")).ShopTools;
  } catch {
    return (await import("./chat-talk")).Talk;
  }
});

export const words = {
  vi: {
    open: "Trò chuyện với Tori", title: "Trợ lý AI của Tori", close: "Đóng khung chat", fresh: "Chat mới",
    clearing: "Đang xóa lịch sử trò chuyện…", clearFailed: "Không thể xóa lịch sử trò chuyện. Hãy thử lại trước khi gửi tin nhắn.", retryClear: "Thử xóa lại",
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
    clearing: "Deleting chat history…", clearFailed: "Could not delete chat history. Try again before sending a message.", retryClear: "Retry deleting chat history",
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
export function why(copy: typeof words.vi, notice = "", cut = false) {
  if (notice === "bot_paused") return copy.paused;
  if (notice === "too_many") return copy.tooMany;
  if (notice === "no_model" || notice === "disabled") return `${copy.limits[notice]} ${copy.unmatched}`;
  return copy.limits[notice] ?? (cut ? copy.cut : copy.fallback);
}

type Turn = {
  key: number;
  question: string;
  photo?: File;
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
type With = { locale: Locale; threadId?: string; filters?: Filters; instead?: number; photo?: File; action?: (event: unknown, signal: AbortSignal, turn: number) => void };

const store = "tori-talk";
const clearPending = "tori-talk-clear-pending";
const kept = 20;
export const limit = 640; // Characters in one question.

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
export type Flow = { turn: number; starts: { wait: number; pace: number }[] };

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
  const [clearing, setClearing] = useState<"pending" | "failed" | undefined>(() => sessionStorage.getItem(clearPending) ? "failed" : undefined);
  const deleting = useRef<AbortController | null>(null);
  const controller = useRef<AbortController | null>(null);
  const { turns } = talk;
  const busy = turns.at(-1)?.state === "asking";

  useEffect(() => sessionStorage.setItem(store, JSON.stringify({ ...talk, turns: talk.turns.filter((turn) => !turn.photo) })), [talk]);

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
  async function ask(question: string, { locale, threadId, filters, instead, photo, action }: With) {
    const message = question.trim();
    if (!message || controller.current || confirming || clearing || deleting.current) return;
    const copy = words[locale];
    const active = controller.current = new AbortController();
    const before = turns.filter((_, index) => index !== instead).slice(-kept);
    const at = before.length;
    const key = Date.now();
    setTalk((old) => ({ ...old, turns: [...before, { key, question: message, photo, text: [], sources: [], cards: [], comparison: [], state: "asking" }] }));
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
      const metadata = JSON.stringify({
        message, locale, thread_id: threadId, filters, viewing,
        product_ids: [...new Set([...(viewing ? [viewing] : []), ...talk.recent])].slice(0, 8),
      });
      const response = await fetch(photo ? "/api/chat/photo" : "/api/chat/stream", {
        method: "POST", signal: active.signal,
        headers: { "Content-Type": photo ? "application/octet-stream" : "application/json", Accept: "text/event-stream", ...(action && !photo ? { "X-Tori-Shop-Tools": "1" } : {}) },
        body: photo ? new Blob([metadata, "\n", photo]) : metadata,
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
        } else if (name === "action") {
          if (!photo) action?.(data, active.signal, key);
        } else if (name === "notice") {
          if (data.code !== "handover") cut = !!answer.length;
          if (data.code !== "handover") notice = data.code;
          change(at, data.code === "handover" ? { handover: data.reason ?? "other" } : { ...nothing, notice: data.code, cut });
        } else if (name === "done") {
          if (!photo) setTalk((old) => ({ ...old, recent: [...new Set([...data.product_ids, ...old.recent])].slice(0, 8) }));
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
    if (clearing || deleting.current) return;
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

  function clearLocal() {
    controller.current?.abort();
    controller.current = null;
    setTalk({ turns: [], recent: [] });
    setDraft("");
    announce("");
  }

  /** A new talk, here and in the memory of the server. */
  function forget(everywhere = true) {
    if (!everywhere) {
      deleting.current?.abort();
      deleting.current = null;
      clearLocal();
      // A deletion that failed belongs to the person before.
      sessionStorage.removeItem(clearPending);
      setClearing(undefined);
      return;
    }
    if (controller.current || confirming || deleting.current) return;
    const active = deleting.current = new AbortController();
    sessionStorage.setItem(clearPending, "1");
    setClearing("pending");
    const signal = AbortSignal.any([active.signal, AbortSignal.timeout(15_000)]);
    void fetch("/api/chat/history", { method: "DELETE", signal }).catch(() => undefined).then((response) => {
      if (deleting.current !== active) return;
      deleting.current = null;
      if (!response?.ok) {
        setClearing("failed");
        return;
      }
      clearLocal();
      sessionStorage.removeItem(clearPending);
      setClearing(undefined);
    });
  }

  return {
    turns, busy, confirming, clearing, status, announcement, announce, flow, viewing, open, setOpen, draft, setDraft, ask, confirm, rate, forget,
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
export function useQuestions(locale: Locale, slug?: string) {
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

export function NewChat({ locale }: { locale: Locale }) {
  const { turns, forget, busy, confirming, clearing } = useChat();
  const copy = words[locale];
  const label = clearing === "failed" ? copy.retryClear : copy.fresh;
  return (!!turns.length || !!clearing) && <Button variant="ghost" className="chat-fresh" aria-label={label} title={label} disabled={busy || confirming || clearing === "pending"} onClick={() => forget()}><SquarePen aria-hidden="true" /></Button>;
}

const narrow = "(max-width: 720px)"; // As in chat.css: here the panel covers the page.
function watchWidth(changed: () => void) {
  const query = matchMedia(narrow);
  query.addEventListener("change", changed);
  return () => query.removeEventListener("change", changed);
}

/** The bird in the shop header. Its panel stays open while browsing. */
export function ChatDock({ locale }: { locale: Locale }) {
  const copy = words[locale];
  const { open, setOpen } = useChat();
  const input = useRef<HTMLTextAreaElement | null>(null);
  const focusOnMount = useRef(false);
  const composer = useCallback((node: HTMLTextAreaElement | null) => {
    if (node === null && input.current === document.activeElement) focusOnMount.current = true;
    input.current = node;
    if (node && focusOnMount.current) {
      focusOnMount.current = false;
      node.focus({ preventScroll: true });
    }
  }, []);
  const [enabled, setEnabled] = useState<boolean>();
  const [compact, setCompact] = useState(false);
  useEffect(() => {
    if (!open || enabled !== undefined) return;
    const controller = new AbortController();
    const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(2000)]);
    void fetch("/api/chat/capabilities", { method: "POST", signal })
      .then(async (response) => response.ok && (await response.json()).shop_tools === true, () => false)
      .catch(() => false)
      .then((supported) => { if (!controller.signal.aborted) setEnabled(supported); });
    return () => controller.abort();
  }, [open, enabled]);
  const covers = useSyncExternalStore(watchWidth, () => matchMedia(narrow).matches);
  if (useMatch("/assistant")) return null;
  const loading = open && <div className="chat" role="status">{locale === "vi" ? "Đang mở trợ lý…" : "Opening chat…"}</div>;

  /** On a phone the panel covers the page that a link in it opens. */
  function follow({ target }: MouseEvent) {
    const link = (target as Element).closest("a");
    if (link && (link.pathname === "/support" || covers)) setOpen(false);
  }

  return <Dialog.Root open={open} onOpenChange={setOpen} modal={covers && !compact} disablePointerDismissal>
    <Dialog.Trigger className="chat-open" aria-label={copy.open} onClick={() => { if (!open) playShopSound("bird"); }}><BirdMark /></Dialog.Trigger>
    <Dialog.Portal keepMounted={enabled}>
      <Dialog.Popup className="chat-panel" data-shop-peek={compact || undefined} onClick={follow} initialFocus={(type) => {
        focusOnMount.current = type !== "touch" && !input.current;
        // A panel that covers the page takes the keyboard even while its field still loads.
        return type === "touch" ? true : input.current ?? covers;
      }}>
        {/* Not a <header>: the page has its banner already. */}
        <div>
          <BirdMark />
          <Dialog.Title>{copy.title}</Dialog.Title>
          <NewChat locale={locale} />
          <Link className="chat-staff" to="/support" aria-label={copy.staff} title={copy.staff}><Headset aria-hidden="true" />{locale === "vi" ? "Nhân viên" : "Staff"}</Link>
          <Dialog.Close aria-label={copy.close} title={copy.close}><X aria-hidden="true" /></Dialog.Close>
        </div>
        {enabled === undefined ? loading : <Suspense fallback={loading}>
          {enabled ? <ShopTools locale={locale} input={composer} compact={setCompact} />
            : open && <DockTalk locale={locale} input={composer} dock />}
        </Suspense>}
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
