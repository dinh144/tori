import { useEffect, useRef, useState } from "react";

type Thread = { id: string; created_at: string; assigned: boolean; closed: boolean; position: number | null };
type Inbox = { role: string; order_id: string | null; threads: Thread[]; open: boolean; next_open: string | null };
export type StaffMessage = { seq: number; staff: boolean; body: string; sent_at: string };

// Only that this tab talks to staff; the conversation itself stays on the server.
const flag = "tori-chat-staff";

async function request<T>(path: string, data?: unknown, signal?: AbortSignal): Promise<T> {
  const response = await fetch(`/api/support/${path}`, {
    signal, method: data === undefined ? "GET" : "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data),
  });
  if (!response.ok) throw response.status;
  return response.json();
}

/** The visitor's open conversation with staff, read every few seconds while they want one. */
export function useStaff(threadId?: string) {
  const [active, setActive] = useState(() => !!threadId || sessionStorage.getItem(flag) === "1");
  const [inbox, setInbox] = useState<Inbox>();
  const [messages, setMessages] = useState<StaffMessage[]>([]);
  const [trouble, setTrouble] = useState<"" | "signed_out" | "offline">("");
  const [failed, setFailed] = useState(0);
  const [turn, setTurn] = useState(0);
  const pending = useRef<{ body: string; client_id: string } | null>(null);
  const operator = inbox?.role === "staff" || inbox?.role === "admin";
  const own = (box: Inbox) => box.role === "staff" || box.role === "admin" ? undefined
    : box.threads.find((item) => item.id === threadId && !item.closed) ?? box.threads.findLast((item) => !item.closed);
  const thread = inbox && own(inbox);

  function talk(on: boolean) {
    if (on) sessionStorage.setItem(flag, "1");
    else sessionStorage.removeItem(flag);
    setActive(on);
  }

  useEffect(() => {
    if (!active) return;
    const controller = new AbortController();
    const { signal } = controller;
    let timer: number;
    let after = 0;
    let current = "";
    async function poll() {
      try {
        const box = await request<Inbox>("threads", undefined, signal);
        const open = own(box);
        if (open) {
          if (open.id !== current) after = 0;
          current = open.id;
          const batch = await request<{ messages: StaffMessage[] }>(`threads/${open.id}/messages?after=${after}`, undefined, signal);
          if (signal.aborted) return;
          const first = after === 0;
          if (first || batch.messages.length) setMessages((old) => first ? batch.messages : [...old, ...batch.messages]);
          after = batch.messages.at(-1)?.seq ?? after;
        }
        if (signal.aborted) return;
        setInbox(box);
        setTrouble("");
      } catch (error) {
        if (signal.aborted) return;
        if (error === 401 || error === 403) {
          setInbox(undefined);
          setTrouble("signed_out");
          return;
        }
        setTrouble("offline");
      }
      timer = window.setTimeout(poll, 2500);
    }
    void poll();
    return () => { controller.abort(); clearTimeout(timer); };
  }, [active, turn, threadId]);

  async function send(body: string) {
    if (pending.current?.body !== body) pending.current = { body, client_id: crypto.randomUUID() };
    setFailed(0);
    try {
      await request(thread ? `threads/${thread.id}/messages` : "threads", thread ? pending.current : { ...pending.current, order_id: inbox?.order_id });
      pending.current = null;
      return true;
    } catch (error) {
      setFailed(typeof error === "number" ? error : 500);
      return false;
    } finally {
      setTurn((count) => count + 1);
    }
  }

  async function end() {
    if (thread) await request(`threads/${thread.id}/close`, {}).catch(() => setFailed(500));
    talk(false);
    setInbox(undefined);
    setMessages([]);
  }

  const state: "ai" | "asking" | "waiting" | "joined" = !active ? "ai" : !thread ? "asking" : thread.assigned ? "joined" : "waiting";
  return { state, thread, inbox, messages, trouble, failed, operator, talk, send, end };
}
