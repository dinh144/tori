import { memo, useEffect, useRef, useState, type ReactNode, type Ref } from "react";
import { ArrowUp, Headset, Square, ThumbsDown, ThumbsUp } from "lucide-react";
import { Link } from "react-router";
import { formatPrice, shopTime, type Locale } from "./api";
import type { AssistantCard } from "./assistant-stream";
import { mainFacts } from "./bike-facts";
import { BirdMark } from "./bird-mark";
import { useChat, useQuestions, why, words, limit, type Filters, type Flow } from "./chat";
import { Button } from "./components/ui/button";
import { Checkbox } from "./components/ui/checkbox";
import { Textarea } from "./components/ui/textarea";
import { extraPart } from "./lazy-page";
import { ProductPhoto } from "./media";
import { RecallWarning } from "./recall";
import { optionText } from "./variant-choices";

const VoiceInput = extraPart(async () => (await import("./voice-input")).VoiceInput);

function SentPhoto({ file, label }: { file: File; label: string }) {
  const [url, setUrl] = useState<string>();
  useEffect(() => {
    const preview = URL.createObjectURL(file);
    setUrl(preview);
    return () => URL.revokeObjectURL(preview);
  }, [file]);
  return url && <img className="shop-chat-sent-photo" src={url} alt={label} />;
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
  return <div className="chat-comparison" role="region" aria-label={copy.comparison}>
    <div className="chat-comparison-scroll" tabIndex={0} role="group" aria-label={copy.comparison}>
      <table>
        <caption>{copy.comparison}</caption>
        <thead><tr><th scope="col">{copy.product}</th>{items.map((item) => <th scope="col" key={item.slug}><Link to={pageOf(item)}>{item.name}</Link></th>)}</tr></thead>
        <tbody>
          <tr><th scope="row">{copy.price}</th>{items.map((item) => <td key={item.slug}>{priceOf(item, locale)}</td>)}</tr>
          <tr><th scope="row">{copy.stock}</th>{items.map((item) => <td key={item.slug}>{item.available === null ? "—" : copy.left(item.available)}</td>)}</tr>
          {labels.map((label) => <tr key={label}><th scope="row">{label}</th>{facts.map((one, index) => <td key={items[index].slug}><span title={one.get(label)}>{one.get(label) ?? "—"}</span></td>)}</tr>)}
        </tbody>
      </table>
    </div>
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

export function Talk({ locale, threadId, getFilters, chosen = [], input, shop, dock = false, controls, results }: {
  locale: Locale;
  dock?: boolean;
  controls?: ReactNode;
  results?: ReactNode;
  threadId?: string;
  getFilters?: () => Filters | undefined;
  chosen?: string[]; // What the bike filter has found: the staff may need it, too.
  input?: Ref<HTMLTextAreaElement>;
  shop?: { photo?: File; clearPhoto: () => void; action: (event: unknown, signal: AbortSignal, turn: number) => void; picker: ReactNode; preview: ReactNode; steps: (turn: number) => ReactNode; intro: ReactNode; privacy: string; photoQuestion: string; sentPhoto: string };
}) {
  const copy = words[locale];
  const chat = useChat();
  const { turns, busy, clearing, flow, viewing, draft, setDraft } = chat;
  const questions = useQuestions(locale, turns.length ? undefined : viewing);
  const scroll = useRef<HTMLDivElement>(null);
  const log = useRef<HTMLDivElement>(null);
  const newest = turns.at(-1);
  const paused = newest?.notice === "bot_paused";
  const shown = newest?.key;
  const ideas = questions.length ? questions : controls
    ? [copy.ideas[0], copy.ideas[2], copy.ideas[3], copy.ideas[1], copy.ideas[4]]
    : copy.ideas;
  const visibleIdeas = dock ? 2 : 3;
  const starters = (items: string[]) => <ul className="chat-choices">{items.map((idea) => <li key={idea}>
    <Button variant="outline" disabled={!!clearing} onClick={() => ask(idea)}>{idea}</Button>
  </li>)}</ul>;

  useEffect(() => {
    const last = log.current?.querySelector(".chat-turn:last-child");
    if (shown && last instanceof HTMLElement && scroll.current) scroll.current.scrollTop = last.offsetTop;
  }, [shown]);

  function ask(question: string, instead?: number, photo?: File) {
    // The button they pressed may be gone now. This keeps their place without a phone's keyboard.
    if (document.activeElement instanceof HTMLButtonElement) log.current?.focus({ preventScroll: true });
    void chat.ask(question, { locale, threadId, filters: getFilters?.(), instead, photo, action: shop?.action });
  }

  function write() {
    if (busy || clearing || paused || (!draft.trim() && !shop?.photo)) return;
    ask(draft.trim() || shop?.photoQuestion || "", undefined, shop?.photo);
    if (shop?.photo) shop.clearPhoto();
    setDraft("");
  }

  // The visitor's own last two questions, not a paraphrase: a request for staff alone says little.
  const shareable = turns.filter((turn) => !turn.photo);
  const names = [...new Set(shareable.toReversed().flatMap((turn) => [...turn.cards, ...turn.comparison]).map((item) => item.name))].slice(0, 4);
  const replied = shareable.findLast(({ text }) => text.length)?.text.map((sentence) => sentence.trim()).join(" ");
  const summary = shareable.length ? [
    `${copy.summary} ${copy.reasons[newest?.handover ?? "other"] ?? copy.reasons.other}`,
    ...(names.length ? [`${copy.products}: ${names.join(" · ")}`] : []),
    `${copy.asked}: ${shareable.slice(-2).map(({ question }) => `“${question}”`).join(" → ")}`,
    ...(replied ? [`${copy.replied}: ${replied.length > 300 ? `${replied.slice(0, 300)}…` : replied}`] : []),
    ...chosen,
  ] : chosen;

  return <div className={shop ? "chat shop-chat" : "chat"}>
    {clearing === "pending" && <p role="status">{copy.clearing}</p>}
    {clearing === "failed" && <p role="alert">{copy.clearFailed}</p>}
    <div className="chat-content" ref={scroll}>
    {!turns.length && <div className="chat-hello">
      {shop?.intro}
      <p>{dock ? (locale === "vi" ? "Bạn cần tìm gì?" : "What are you looking for?")
        : (locale === "vi" ? "Bạn muốn tìm xe nào?" : "What bike are you looking for?")}</p>
      {starters(ideas.slice(0, visibleIdeas))}
      {ideas.length > visibleIdeas && <details><summary>{dock
        ? (locale === "vi" ? "Xem thêm" : "More")
        : (locale === "vi" ? "Thêm câu hỏi" : "More questions")}</summary>{starters(ideas.slice(visibleIdeas))}</details>}
    </div>}
    {controls}
    <div className="chat-log" ref={log} role="log" aria-live="off" aria-label={copy.log} tabIndex={turns.length ? 0 : -1}>
      {turns.map((turn, index) => {
        const last = index === turns.length - 1;
        const starts = flow?.turn === index ? flow.starts : undefined;
        const { id, proposal } = turn;
        return <section key={turn.key} className="chat-turn">
          <div className="chat-question">
            {turn.photo && shop && <SentPhoto file={turn.photo} label={shop.sentPhoto} />}
            {turn.question}
          </div>
          <div className="chat-answer" data-flowing={!!starts} data-waiting={turn.state === "asking" && !turn.text.length} aria-busy={turn.state === "asking"}>
            <BirdMark />
            <div>
              {turn.state === "asking" && !turn.text.length && <p className="chat-status">{chat.status}</p>}
              {!!turn.text.length && turn.notice && !turn.cut && <small>{copy.limits[turn.notice] ?? copy.busy} {copy.ready}</small>}
              {!!turn.text.length && <Words text={turn.text} starts={starts} />}
              {shop?.steps(turn.key)}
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
                  <Button disabled={chat.confirming || busy || !!clearing} onClick={() => void chat.confirm(index, proposal.id)}>{copy.confirm}</Button>
                  <Button variant="outline" disabled={chat.confirming} onClick={() => chat.dismiss(index)}>{copy.dismiss}</Button>
                </div>
              </div>}
              {turn.cart && <p role="status">{copy[turn.cart]} {turn.cart === "added" && <Link to="/cart">{copy.cart}</Link>}</p>}
              {turn.state === "stopped" && <p className="chat-status">{copy.stopped}</p>}
              {turn.state === "failed" && <p role="alert">{turn.notice ? why(copy, turn.notice, turn.cut)
                : (dock ? (locale === "vi" ? "Chưa gửi được câu hỏi" : "Couldn’t send your question")
                  : (locale === "vi" ? "Chưa nhận được câu trả lời" : "No reply received"))}</p>}
              {turn.state === "failed" && last && !paused && <div className="chat-choices">
                {!turn.photo && !copy.limits[turn.notice ?? ""] && <Button variant="outline" disabled={!!clearing} onClick={() => ask(turn.question, index)}>{locale === "vi" ? "Gửi lại" : "Resend"}</Button>}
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
    {results}
    </div>
    <small className="chat-review">{copy.kept}</small>
    {shop?.preview}
    <form className="chat-form" onSubmit={(event) => { event.preventDefault(); write(); }}>
      {shop?.picker}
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
        : <Button type="submit" aria-label={dock ? (locale === "vi" ? "Gửi" : "Send") : copy.ask} title={copy.ask} disabled={paused || chat.confirming || !!clearing || (!draft.trim() && !shop?.photo)}><ArrowUp aria-hidden="true" /></Button>}
    </form>
    <small className="chat-privacy" id="chat-privacy">{copy.privacy}{shop && ` ${shop.privacy}`}</small>
    <p className="sr-only" aria-live="polite" aria-atomic="true">{chat.announcement}</p>
  </div>;
}
