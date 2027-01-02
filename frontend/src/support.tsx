import { useEffect, useRef, useState } from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { Link, useLocation, useMatch } from "react-router";
import { orderCode, type Locale } from "./api";
import { BirdMark } from "./bird-mark";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { Textarea } from "./components/ui/textarea";
import { Switch } from "./components/ui/switch";
import { FaultPhotos } from "./fault-photos";
import type { PhotoPicker } from "./photo-picker";
import { maxPhotos, PhotoFailed, photoReason, uploadAgain, uploadPhotos, usePhotos } from "./photo-upload";
import { DraftButton } from "./staff-draft";
import { useLeaveQuestion } from "./confirm-button";
import { ErrorState, Loading, Nothing, PageHeader, Rows, useNavCount, WaitButton } from "./states";
import "./support.css";

type Thread = { id: string; created_at: string; assigned: boolean; closed: boolean; position: number | null; customer_name?: string | null; order_id?: string | null; newest_order?: boolean; preview?: string | null };
type Inbox = { role: string; order_id: string | null; threads: Thread[]; open: boolean; next_open: string | null };
type Message = { seq: number; staff: boolean; body: string; sent_at: string; photo_ids?: string[] };
type Shift = { start: string; end: string } | null;
type Hours = { revision: number; week: Shift[]; holidays: Record<string, Shift> };

async function request<T>(path: string, data?: unknown, signal?: AbortSignal): Promise<T> {
  const response = await fetch("/api/support/" + path, {
    signal, method: data === undefined ? "GET" : path === "hours" ? "PUT" : "POST",
    headers: { "Content-Type": "application/json" }, body: JSON.stringify(data),
  });
  if (!response.ok) throw response.status;
  return response.json();
}

export function Support({ locale, embedded }: { locale: Locale; embedded?: boolean }) {
  const { state } = useLocation();
  const staffRoute = !!useMatch("/admin/support");
  const vi = locale === "vi";
  const [inbox, setInbox] = useState<Inbox>();
  const [selected, select] = useState(() => typeof state?.threadId === "string" ? state.threadId : "");
  const [messages, setMessages] = useState<Message[]>([]);
  const [offline, setOffline] = useState(false);
  const [signedOut, setSignedOut] = useState(false);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState<"" | "retry" | "unconfirmed" | "send" | "threads" | "messages">("");
  const [draft, setDraft] = useState(() => Array.isArray(state?.shoppingChat)
    ? state.shoppingChat.filter((line: unknown) => typeof line === "string").join("\n").slice(0, 2000) : "");
  const [refresh, update] = useState(0);
  const [sent, countSent] = useState(0);
  const pending = useRef<{ key: string; client_id: string } | null>(null);
  const chosen = usePhotos();
  const sendingNow = useRef(false);
  const [step, setStep] = useState("");
  const [photoError, setPhotoError] = useState("");
  // Loaded late: its styles would else count on every page of the staff.
  const [Picker, setPicker] = useState<typeof PhotoPicker>();
  useEffect(() => { void import("./photo-picker").then(found => setPicker(() => found.PhotoPicker), () => {}); }, []);
  const log = useRef<HTMLDivElement>(null);
  const follow = useRef(true);
  const arrived = useRef(false);
  const [unread, setUnread] = useState(false);
  const operator = inbox?.role === "staff" || inbox?.role === "admin";
  const desk = staffRoute && operator;
  const thread = inbox?.threads.find(t => t.id === selected);
  const origin = useRef<HTMLButtonElement>(null);
  const queueTitle = useRef<HTMLHeadingElement>(null);
  const threadTitle = useRef<HTMLHeadingElement>(null);
  const composer = useRef<HTMLTextAreaElement>(null);
  const focusRoom = useRef(false);
  const focusQueue = useRef(false);
  const focusComposer = useRef(false);
  useNavCount("support", inbox?.threads.filter(t => !t.assigned && !t.closed).length);
  const format = new Intl.DateTimeFormat(vi ? "vi-VN" : "en-US", {
    timeZone: "Asia/Ho_Chi_Minh", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit",
  });

  const { leave: ask, question } = useLeaveQuestion(locale);
  const leave = (go: () => void) => ask(operator && (!!draft.trim() || chosen.photos.length > 0), go);

  function choose(id: string) {
    if (selected === id) return;
    select(id);
    setMessages([]);
    follow.current = true;
    setUnread(false);
    setDraft("");
    setFailed("");
    setPhotoError("");
    setStep("");
    chosen.clear();
    pending.current = null;
    focusComposer.current = false;
  }

  useEffect(() => {
    if (!desk) return;
    if (thread && focusRoom.current) {
      focusRoom.current = false;
      threadTitle.current?.focus();
    } else if (!thread && (focusQueue.current || origin.current)) {
      (origin.current?.isConnected ? origin.current : queueTitle.current)?.focus();
      origin.current = null;
      focusRoom.current = false;
      focusQueue.current = false;
    }
  }, [desk, thread?.id]);

  useEffect(() => {
    if (desk && thread?.assigned && focusComposer.current) {
      focusComposer.current = false;
      composer.current?.focus();
    }
  }, [desk, thread?.assigned]);

  useEffect(() => {
    const controller = new AbortController();
    const signal = controller.signal;
    let timer: number;
    let after = 0;
    async function poll() {
      try {
        const next = await request<Inbox>("threads", undefined, signal);
        if (signal.aborted) return;
        setInbox(next);
        // On arrival a visitor goes on with their newest open chat, so that nobody queues twice.
        const open = !arrived.current && !selected && (next.role === "customer" || next.role === "guest") && next.threads.findLast(t => !t.closed);
        arrived.current = true;
        if (open) return select(open.id);
        const current = next.threads.find(t => t.id === selected);
        if (selected && !current) choose("");
        if (current && (next.role === "customer" || next.role === "guest" || current.assigned)) {
          const batch = await request<{ messages: Message[] }>("threads/" + selected + "/messages?after=" + after, undefined, signal);
          if (signal.aborted) return;
          const replace = after === 0;
          if (replace || batch.messages.length) {
            setMessages(old => replace ? batch.messages : [...old, ...batch.messages]);
            after = batch.messages.at(-1)?.seq ?? after;
          }
        }
        setOffline(false);
      } catch (error) {
        if (signal.aborted) return;
        if (error === 401 || error === 403) {
          setSignedOut(true);
          setOffline(false);
          setInbox(undefined);
          choose("");
          return;
        }
        if (error === 404) choose("");
        setOffline(true);
      }
      if (!signal.aborted) timer = window.setTimeout(poll, 2500);
    }
    void poll();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [selected, refresh]);

  useEffect(() => {
    const own = messages.at(-1)?.staff === operator;
    if (follow.current || own) toEnd();
    else setUnread(messages.length > 0);
  }, [messages.length]);

  function toEnd() {
    if (log.current) log.current.scrollTop = log.current.scrollHeight;
    follow.current = true;
    setUnread(false);
  }

  /** Someone who scrolled up to read stays where they are. */
  function scrolled(node: HTMLElement) {
    follow.current = node.scrollHeight - node.scrollTop - node.clientHeight < 80;
    if (follow.current) setUnread(false);
  }

  async function act(action: "claim" | "close" | "messages" | "release") {
    const sending = action === "messages";
    const body = draft.trim();
    // Two presses in one frame both see the old state.
    if (busy || sendingNow.current || (sending && !body && !chosen.photos.length)) return;
    // The same words and photos keep their key, so sending again never makes a second message.
    const key = JSON.stringify([body, chosen.photos.map(photo => photo.key)]);
    if (sending && pending.current?.key !== key) pending.current = { key, client_id: crypto.randomUUID() };
    sendingNow.current = true;
    setBusy(true);
    setFailed("");
    setPhotoError("");
    if (sending) chosen.setRefused([]);
    try {
      const path = selected ? "threads/" + selected + "/" + action : "threads";
      const message = sending && { client_id: pending.current!.client_id, body, photo_ids: await uploadPhotos("/api/support/photos", chosen, vi, setStep) };
      const result = await request<Thread>(path, !message ? {} : selected ? message : { ...message, order_id: inbox?.order_id });
      if (desk && action === "claim") {
        if (composer.current) composer.current.focus();
        else focusComposer.current = true;
      }
      if (sending) {
        pending.current = null;
        setDraft("");
        chosen.clear();
        countSent(n => n + 1);
      }
      choose(operator && (result.closed || action === "release") ? "" : result.id);
    } catch (error) {
      if (error instanceof PhotoFailed) {
        setPhotoError(`${error.file}: ${photoReason(error.status, vi)} ${vi ? "Tin nhắn chưa được gửi, nội dung vẫn còn." : "The message was not sent, and your text is still here."}`);
        return;
      }
      if (error === 409 && sending) uploadAgain(chosen);
      setFailed(error === 429 ? "messages" : error === 409 && sending && !selected ? "threads" : sending && desk ? "send" : sending && (typeof error !== "number" || error >= 500) ? "unconfirmed" : "retry");
    } finally {
      sendingNow.current = false;
      setStep("");
      setBusy(false);
      update(n => n + 1);
    }
  }

  /** The chat of an account names no order, so staff must not read the newest one as its subject. */
  function orderLabel(t: Thread) {
    if (!t.newest_order) return vi ? "Đơn hàng" : "Order";
    if (inbox?.role === "admin") return vi ? "Đơn mới nhất" : "Latest order";
    return vi ? "Đơn mới nhất tại cửa hàng của bạn" : "Latest order at your store";
  }

  function status(t: Thread) {
    if (t.closed) return vi ? "Đã kết thúc" : "Closed";
    if (t.assigned) return operator ? (vi ? "Bạn đang hỗ trợ" : "Assigned to you") : (vi ? "Đã có nhân viên tiếp nhận" : "A team member has joined");
    return (vi ? "Vị trí chờ " : "Queue position ") + t.position;
  }

  const title = vi ? "Hỗ trợ trực tuyến" : "Live support";
  const hours = inbox && (inbox.open ? (vi ? "Trong giờ hỗ trợ" : "Within support hours") : inbox.next_open
    ? (vi ? "Ngoài giờ · Mở lại " : "Closed · Next opening ") + format.format(new Date(inbox.next_open)) + " (GMT+7)"
    : (vi ? "Chưa có lịch hỗ trợ" : "No opening scheduled"));

  return <section className={staffRoute ? "support support--desk" : "support"}>
    {staffRoute ? <PageHeader title={title} action={desk && <p className="support-hours" role="status">{hours}</p>} />
      : embedded ? <h1 className="sr-only">{vi ? "Trò chuyện với nhân viên" : "Chat with staff"}</h1>
      : <PageHeader title={vi ? "Trò chuyện với nhân viên" : "Chat with staff"} />}
    {signedOut && embedded && <div className="support-room"><div className="support-intro"><BirdMark />
      <h2>{vi ? "Đăng nhập hoặc mở đơn hàng đã đặt để trò chuyện" : "Sign in or open a guest order to chat"}</h2>
      <p>{vi ? "Mở đơn hàng đặt không cần tài khoản rồi quay lại trang này." : "Open an order you placed without an account, then come back to this page."}</p>
      <div className="support-ways">
        <Button render={<Link to="/account/login" state={{ next: "/support", threadId: state?.threadId, shoppingChat: state?.shoppingChat }} />}>{vi ? "Đăng nhập để trò chuyện" : "Sign in to chat"}</Button>
        <Button variant="outline" render={<Link to="/account/order-access" />}>{vi ? "Mở đơn hàng đã đặt" : "Open guest order"}</Button>
      </div>
      <p>{vi ? "Không cần tài khoản: " : "No account needed: "}<Link className="link" to="/test-ride">{vi ? "Đặt lịch thử xe" : "Book a test ride"}</Link> · <Link className="link" to="/workshop">{vi ? "Đánh giá sửa chữa miễn phí" : "Free repair assessment"}</Link></p>
    </div></div>}
    {signedOut && !embedded && <>
      <div className="support-access">
        <div className="support-member"><Button render={<Link to="/account/login" state={{ next: "/support", threadId: state?.threadId, shoppingChat: state?.shoppingChat }} />}>{vi ? "Đăng nhập để trò chuyện" : "Sign in to chat"}</Button></div>
        <section className="support-guest" aria-labelledby="support-guest-heading">
          <h2 id="support-guest-heading">{vi ? "Mua không cần tài khoản?" : "Checked out as a guest?"}</h2>
          <p>{vi ? "Mở đơn hàng đã đặt rồi quay lại trang này để trò chuyện." : "Open the order you placed, then come back to this page to chat."}</p>
          <Button variant="outline" render={<Link to="/account/order-access" />}>{vi ? "Mở đơn hàng" : "Open guest order"}</Button>
        </section>
      </div>
      <section className="support-bookings" aria-labelledby="support-bookings-heading">
        <h2 id="support-bookings-heading">{vi ? "Đặt lịch không cần tài khoản" : "Book without an account"}</h2>
        <ul><li><Link className="link" to="/test-ride">{vi ? "Đặt lịch thử xe" : "Book a test ride"}</Link></li>
          <li><Link className="link" to="/workshop">{vi ? "Đánh giá sửa chữa miễn phí" : "Free repair assessment"}</Link></li></ul>
      </section>
    </>}
    {offline && (staffRoute ? <div className="notice support-reconnect" data-tone="info">
      <p role="status">{vi ? "Mất kết nối. Đang kết nối lại…" : "Connection lost. Reconnecting…"}</p>
      <Button variant="outline" disabled={busy} onClick={() => update(n => n + 1)}>{vi ? "Thử lại" : "Retry"}</Button>
    </div>
      : <ErrorState title={vi ? "Không tải được tin nhắn" : "Couldn’t load messages"} action={<Button variant="outline" onClick={() => update((value) => value + 1)}>{vi ? "Thử lại" : "Try again"}</Button>} />)}
    {!inbox && !signedOut && !offline && (staffRoute ? <>
      <p role="status" className="support-hours">{vi ? "Đang tải hội thoại…" : "Loading conversations…"}</p>
      <Rows count={4} />
    </> : <div className={embedded ? "support-room" : undefined}><p role="status">{vi ? "Đang tải cuộc trò chuyện…" : "Loading conversation…"}</p><Rows count={4} /></div>)}
    {inbox && <>
      {!desk && <p className="support-hours" role="status">
        {hours}
        {!inbox.open && !operator && (vi ? ". Bạn vẫn có thể gửi tin nhắn." : ". You can still leave a message.")}
      </p>}
      <div className={desk ? "support-layout support-layout--desk" : "support-layout"} data-thread-open={desk && !!thread}>
        {desk ? <section className="support-queue">
          <h2 ref={queueTitle} tabIndex={-1}>{vi ? "Hàng chờ" : "Queue"}</h2>
          {inbox.threads.length ? <ul className="record-list">
            {inbox.threads.map(t => <li key={t.id}>
              <button className="support-record" type="button" aria-pressed={t.id === selected} disabled={busy} onClick={event => {
                const row = event.currentTarget;
                if (t.id === selected) {
                  origin.current = row;
                  threadTitle.current?.focus();
                } else leave(() => {
                  origin.current = row;
                  focusRoom.current = true;
                  choose(t.id);
                });
              }}>
                <span className="sr-only">{vi ? "Mở trò chuyện" : "Open chat"}</span>
                <span className="support-record-copy">
                  {t.customer_name && <strong>{t.customer_name}</strong>}
                  <span>{status(t)}</span>
                  <small><time dateTime={t.created_at}>{format.format(new Date(t.created_at))}</time> · {t.id.slice(0, 6)}</small>
                </span>
                <ChevronRight aria-hidden="true" />
              </button>
            </li>)}
          </ul> : <Nothing next={vi ? "Yêu cầu mới tự hiện ở đây." : "New requests appear here automatically."}>
            {vi ? "Không có yêu cầu đang chờ" : "No requests waiting"}
          </Nothing>}
        </section> : <aside>
          {!operator && <Button disabled={busy} variant={!selected ? "default" : "outline"} onClick={() => choose("")}>{vi ? "Cuộc trò chuyện mới" : "New conversation"}</Button>}
          {operator && !inbox.threads.length && <Nothing next={vi ? "Yêu cầu mới tự hiện ở đây." : "New requests appear here by themselves."}>{vi ? "Không có yêu cầu đang chờ." : "No requests waiting."}</Nothing>}
          {inbox.threads.map(t => <Button key={t.id} aria-pressed={t.id === selected} variant={t.id === selected ? "default" : "outline"} disabled={busy} onClick={() => t.id === selected || leave(() => choose(t.id))}>
            {status(t)}{t.customer_name && <span>{t.customer_name}</span>}<small>{format.format(new Date(t.created_at))} · {t.id.slice(0, 6)}</small>
          </Button>)}
        </aside>}
        <div className="support-room">
          {thread ? <div className="support-actions">
            {desk ? <div className="support-identity">
              <Button variant="ghost" disabled={busy} onClick={() => leave(() => { focusQueue.current = true; choose(""); })}>
                <ChevronLeft aria-hidden="true" />{vi ? "Về hàng chờ" : "Back to queue"}
              </Button>
              <h2 ref={threadTitle} tabIndex={-1}>{thread.customer_name || (vi ? "Trò chuyện" : "Chat") + " " + thread.id.slice(0, 6)}</h2>
              <p>{status(thread)}</p>
            </div> : <strong>{status(thread)}</strong>}
            {inbox.role === "customer" && !thread.closed && !thread.assigned && <Link to="/assistant" state={{ threadId: thread.id }}>
              {vi ? "Hỏi trợ lý Tori" : "Ask the Tori assistant"}
            </Link>}
            {!desk && !thread.closed && (operator && !thread.assigned
              ? <WaitButton busy={busy} onClick={() => act("claim")}>{vi ? "Tiếp nhận" : "Claim chat"}</WaitButton>
              : <WaitButton variant="outline" busy={busy} onClick={() => act("close")}>{vi ? "Kết thúc" : "End chat"}</WaitButton>)}
            {!desk && operator && thread.assigned && !thread.closed && <WaitButton variant="outline" busy={busy} onClick={() => act("release")}>{vi ? "Trả về hàng chờ" : "Return to queue"}</WaitButton>}
          </div> : desk ? <Nothing>{vi ? "Chọn một cuộc trò chuyện" : "Select a conversation"}</Nothing> : <div className="support-intro"><BirdMark />
            <h2>{operator ? (vi ? "Chọn yêu cầu để hỗ trợ" : "Choose a request") : vi ? "Bạn cần giúp gì?" : "How can we help?"}</h2>
            {inbox.order_id && <p>{vi ? "Đơn hàng " : "Order "}{orderCode(inbox.order_id)}</p>}
            {!operator && <p>{vi ? "Gửi câu hỏi để vào hàng chờ. Không gửi mật khẩu hay thông tin thẻ." : "Send a question to join the queue. Keep passwords and card details private."}</p>}
          </div>}
          {operator && thread?.order_id && <p>{!desk && thread.customer_name && <>{thread.customer_name} · </>}<Link to={`/admin/orders/${thread.order_id}`} state={{ from: "/admin/support" }}>{orderLabel(thread)} <span className="staff-id">{orderCode(thread.order_id)}</span></Link></p>}
          {operator && thread && !thread.assigned && <p className="wrap-anywhere">{thread.preview || (vi ? "Tiếp nhận để xem nội dung." : "Claim the chat to see its contents.")}</p>}
          {thread && (!desk || thread.assigned) && <div className="support-log" role="log" ref={log} tabIndex={0} onScroll={event => scrolled(event.currentTarget)}>
            {messages.map(m => <article key={m.seq} data-own={m.staff === operator}>
              <small>{m.staff ? (vi ? "Nhân viên" : "Team") : (vi ? "Khách hàng" : "Customer")} · {format.format(new Date(m.sent_at))}</small>
              {m.body && <div>{m.body}</div>}
              {!!m.photo_ids?.length && <FaultPhotos locale={locale} sources={m.photo_ids.map(id => `/api/support/threads/${selected}/photos/${id}`)}
                label={index => vi ? `Ảnh ${index + 1} của tin nhắn lúc ${format.format(new Date(m.sent_at))}` : `Photo ${index + 1} of the message of ${format.format(new Date(m.sent_at))}`} />}
            </article>)}
          </div>}
          {thread && (!desk || thread.assigned) && unread && <Button type="button" className="support-new" onClick={() => { toEnd(); log.current?.focus(); }}>↓ {vi ? "Tin nhắn mới" : "New message"}</Button>}
          {desk && thread && !thread.closed && <div className="support-thread-tools">
            {thread.assigned ? <>
              <WaitButton variant="outline" busy={busy} onClick={() => act("release")}>{vi ? "Trả về hàng chờ" : "Return to queue"}</WaitButton>
              <WaitButton variant="outline" busy={busy} onClick={() => act("close")}>{vi ? "Kết thúc" : "End chat"}</WaitButton>
            </> : <WaitButton busy={busy} onClick={() => act("claim")}>{vi ? "Tiếp nhận" : "Claim chat"}</WaitButton>}
          </div>}
          {operator && thread?.assigned && !thread.closed && <DraftButton<{ text: string; left_out: number; promises: number }> key={thread.id + sent} locale={locale} disabled={busy}
            path={`/support/threads/${thread.id}/draft`} body={{ locale }} label={vi ? "Soạn nháp" : "Write a draft"}
            use={({ text }) => { let before = ""; setDraft((old: string) => { before = old; return text; }); return () => setDraft(before); }} />}
          {!thread?.closed && (!operator || thread?.assigned) && <form onSubmit={event => { event.preventDefault(); void act("messages"); }}>
            <Textarea ref={desk ? composer : undefined} aria-label={vi ? "Tin nhắn" : "Message"} placeholder={vi ? "Viết tin nhắn…" : "Write a message…"} maxLength={2000} value={draft} readOnly={busy} onChange={event => setDraft(event.target.value)} />
            <WaitButton type="submit" busy={busy} disabled={!draft.trim() && !chosen.photos.length}>{vi ? "Gửi" : "Send"}</WaitButton>
            {Picker && <Picker compact chosen={chosen} vi={vi} disabled={busy} label={vi ? "Tệp ảnh gửi kèm" : "Photo files to attach"}
              hint={vi ? `Tối đa ${maxPhotos} ảnh JPEG hoặc PNG, mỗi ảnh 8 MiB.` : `Up to ${maxPhotos} JPEG or PNG photos, 8 MiB each.`}
              changed={announcement => { setPhotoError(""); setStep(announcement); }} />}
          </form>}
          <p role="status" className="support-step">{step}</p>
          {photoError && <p role="alert">{photoError}</p>}
          {failed === "threads" && <p role="alert">{vi ? "Bạn đang có ba cuộc trò chuyện chưa kết thúc. Hãy viết tiếp trong một cuộc, hoặc kết thúc bớt rồi gửi lại." : "You already have three open conversations. Write in one of them, or end one and send again."}</p>}
          {failed === "messages" && <p role="alert">{vi ? "Bạn đã gửi nhiều tin trong ít phút. Hãy đợi 10 phút rồi gửi lại; tin đang viết vẫn còn đây." : "You sent many messages in a few minutes. Wait 10 minutes, then send again; your draft stays here."}</p>}
          {failed === "unconfirmed" && <p role="alert">{vi ? "Chưa xác nhận tin nhắn. Kiểm tra cuộc trò chuyện trước khi gửi lại; tin đang viết vẫn còn đây." : "Message unconfirmed. Check the conversation before you send again; your draft stays here."}</p>}
          {failed === "send" && <p role="alert">{vi ? "Chưa gửi được tin nhắn" : "Message not sent"}</p>}
          {failed === "retry" && <p role="alert">{vi ? "Không thể hoàn tất. Kiểm tra cuộc trò chuyện và thử lại." : "Could not complete the request. Check the conversation and retry."}</p>}
        </div>
      </div>
      {inbox.role === "admin" && <HoursEditor vi={vi} />}
      {question}
    </>}
  </section>;
}

function HoursEditor({ vi }: { vi: boolean }) {
  const [hours, setHours] = useState<Hours>();
  const [date, setDate] = useState("");
  const [status, setStatus] = useState("");
  const days = vi ? ["Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ nhật"]
    : ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
  useEffect(() => {
    request<Hours>("hours").then(setHours).catch(() => setStatus("error"));
  }, []);

  function interval(label: string, value: Shift, change: (shift: Shift) => void) {
    return <div className="support-shift">
      <Switch aria-label={label} checked={!!value} onCheckedChange={on => change(on ? { start: "", end: "" } : null)} />
      <strong>{label}</strong>
      {value ? <>
        <Input type="time" required aria-label={label + (vi ? " mở" : " start")} value={value.start} onChange={e => change({ ...value, start: e.target.value })} />
        <Input type="time" required aria-label={label + (vi ? " đóng" : " end")} value={value.end} onChange={e => change({ ...value, end: e.target.value })} />
      </> : <span>{vi ? "Nghỉ" : "Closed"}</span>}
    </div>;
  }

  function edit(value: Hours) {
    setStatus("");
    setHours(value);
  }

  return <details className="support-editor">
    <summary>{vi ? "Giờ hỗ trợ (GMT+7)" : "Support hours (GMT+7)"}</summary>
    {!hours && !status && <Loading locale={vi ? "vi" : "en"} />}
    {hours && <form onSubmit={async event => {
      event.preventDefault();
      setStatus("saving");
      try {
        setHours(await request<Hours>("hours", hours));
        setStatus("saved");
      } catch (error) { setStatus(error === 409 ? "stale" : "error"); }
    }}>
      <fieldset disabled={status === "saving"}>
        {hours.week.map((shift, i) => <div key={i}>{interval(days[i], shift, value => edit({ ...hours, week: hours.week.with(i, value) }))}</div>)}
        <h3>{vi ? "Lịch riêng theo ngày" : "Holiday overrides"}</h3>
        {Object.entries(hours.holidays).sort().map(([day, shift]) => <div key={day}>
          {interval(day, shift, value => edit({ ...hours, holidays: { ...hours.holidays, [day]: value } }))}
          <Button type="button" variant="outline" onClick={() => {
            const holidays = { ...hours.holidays };
            delete holidays[day];
            edit({ ...hours, holidays });
          }}>{vi ? "Xóa ngày" : "Remove date"}</Button>
        </div>)}
        <div className="support-actions">
          <Input type="date" aria-label={vi ? "Ngày" : "Date"} value={date} onChange={e => setDate(e.target.value)} />
          <Button type="button" variant="outline" disabled={!date || date in hours.holidays} onClick={() => {
            edit({ ...hours, holidays: { ...hours.holidays, [date]: null } });
            setDate("");
          }}>{vi ? "Thêm ngày" : "Add date"}</Button>
        </div>
        <Button type="submit">{vi ? "Lưu lịch" : "Save hours"}</Button>
      </fieldset>
    </form>}
    <p role="status">
      {status === "saved" && (vi ? "Đã lưu lịch." : "Hours saved.")}
      {status === "stale" && (vi ? "Lịch đã thay đổi. Hãy tải lại trang." : "Hours changed. Reload this page.")}
      {status === "error" && (vi ? "Kiểm tra giờ mở và đóng rồi thử lại." : "Check opening and closing times and retry.")}
    </p>
  </details>;
}
