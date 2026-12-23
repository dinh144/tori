import { createContext, use, useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { ReactNode, RefObject } from "react";
import { useLocation, useMatch } from "react-router";
import type { Locale } from "./api";
import { BirdMark } from "./bird-mark";
import { Button } from "./components/ui/button";
import { lazyPage, PageBoundary } from "./lazy-page";
import "./chat-dock.css";

// The chat's code loads when the visitor first opens it.
const AssistantChat = lazyPage(async () => (await import("./assistant")).AssistantChat);

export type ChatProduct = { slug: string; name: string; gear?: boolean };
export type ChatFilters = { locale: Locale; style: string; size: string; budget_vnd: number };
type Chat = {
  open: boolean; full: boolean; unread: boolean; product?: ChatProduct;
  show: () => void; close: () => void; setUnread: (unread: boolean) => void; setProduct: (product?: ChatProduct) => void;
  /** What the bike filter of the full page holds, for the question and for staff. */
  filters: RefObject<() => ChatFilters | undefined>; found: string[]; setFound: (found: string[]) => void;
};
const ChatContext = createContext<Chat | null>(null);

export function useChat() {
  const chat = use(ChatContext);
  if (!chat) throw new Error("Missing chat provider");
  return chat;
}

/** The product on the page goes with the question until the visitor leaves the page or removes it. */
export function useChatProduct(product: ChatProduct | undefined) {
  const { setProduct } = useChat();
  const { slug, name, gear } = product ?? {};
  useEffect(() => {
    if (!slug || !name) return;
    setProduct({ slug, name, gear });
    return () => setProduct(undefined);
  }, [slug, name, gear, setProduct]);
}

export function ChatProvider({ children }: { children: ReactNode }) {
  const full = !!useMatch("/assistant");
  const [open, setOpen] = useState(false);
  const [unread, setUnread] = useState(false);
  const [product, setProduct] = useState<ChatProduct>();
  const [found, setFound] = useState<string[]>([]);
  const filters = useRef<() => ChatFilters | undefined>(() => undefined);
  const opener = useRef<Element | null>(null);
  const show = useCallback(() => {
    opener.current = document.activeElement;
    setUnread(false);
    setOpen(true);
  }, []);
  const close = useCallback(() => {
    setOpen(false);
    // The page is inert on a phone until the next paint.
    requestAnimationFrame(() => {
      const back = opener.current?.isConnected ? opener.current : document.querySelector(".chat-button");
      if (back instanceof HTMLElement) back.focus();
    });
  }, []);
  const chat = useMemo(() => ({ open: open || full, full, unread, product, show, close, setUnread, setProduct, filters, found, setFound }),
    [open, full, unread, product, show, close, found]);
  return <ChatContext value={chat}>{children}</ChatContext>;
}

export function ChatButton({ locale }: { locale: Locale }) {
  const { open, full, unread, show, close } = useChat();
  const vi = locale === "vi";
  return <button onClick={full ? undefined : open ? close : show} className="chat-button" type="button" aria-expanded={open} aria-controls="chat-dock"
    data-bird-label={vi ? "Hỏi AI" : "Ask AI"} data-unread={unread || undefined}>
    <BirdMark /><span>{vi ? "Hỏi AI" : "Ask AI"}</span>{unread && <span className="sr-only">{vi ? "(có câu trả lời mới)" : "(new answer)"}</span>}
  </button>;
}

export function AskButton({ locale, gear }: { locale: Locale; gear?: boolean }) {
  const { show } = useChat();
  return <Button variant="outline" className="ask-product" onClick={show}>{locale === "vi" ? (gear ? "Hỏi về sản phẩm này" : "Hỏi về xe này") : gear ? "Ask about this product" : "Ask about this bike"}</Button>;
}

const phoneQuery = "(max-width: 720px)";

/** One chat for the whole shop: a panel beside the page, a sheet on phones, and part of the page at /assistant. */
export function ChatDock({ locale }: { locale: Locale }) {
  const { open, full, close } = useChat();
  const { pathname } = useLocation();
  const [loaded, setLoaded] = useState(open);
  const [phone, setPhone] = useState(() => matchMedia(phoneQuery).matches);
  const dock = useRef<HTMLElement>(null);
  const modal = open && phone && !full;
  if (open && !loaded) setLoaded(true);

  useEffect(() => {
    const media = matchMedia(phoneQuery);
    const change = () => setPhone(media.matches);
    media.addEventListener("change", change);
    return () => media.removeEventListener("change", change);
  }, []);

  useEffect(() => {
    if (!modal) return;
    const rest = [...document.querySelectorAll<HTMLElement>(".site-header, #main, .site-footer, .skip-link")];
    rest.forEach((part) => { part.inert = true; });
    // The on-screen keyboard makes the visible part of the page smaller, so the sheet follows it.
    const view = window.visualViewport;
    const fit = () => {
      dock.current?.style.setProperty("--view", `${view?.height ?? innerHeight}px`);
      dock.current?.style.setProperty("--view-top", `${view?.offsetTop ?? 0}px`);
    };
    fit();
    view?.addEventListener("resize", fit);
    view?.addEventListener("scroll", fit);
    return () => {
      rest.forEach((part) => { part.inert = false; });
      view?.removeEventListener("resize", fit);
      view?.removeEventListener("scroll", fit);
    };
  }, [modal]);

  if (!loaded) return null;
  return <aside id="chat-dock" ref={dock} className="chat-dock" hidden={!open} data-full={full || undefined}
    role={modal ? "dialog" : "region"} aria-modal={modal || undefined} aria-labelledby="assistant-chat-heading"
    onKeyDown={(event) => { if (event.key === "Escape" && !full && !event.nativeEvent.isComposing) close(); }}>
    <PageBoundary locale={locale} path={pathname}><AssistantChat locale={locale} phone={phone} /></PageBoundary>
  </aside>;
}
