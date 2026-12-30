export type AssistantCard = {
  slug: string; kind: string; category: string; name: string; poster_path: string | null;
  from_price_vnd: number | null; available: number | null; specs?: Record<string, unknown> | null;
};
export type AssistantProposal = {
  slug: string;
  id: string; sku: string; name: string; options: Record<string, string>; unit_vnd: number;
  quantity: number; previous_quantity: number; expires_at: string;
};
export type AssistantEvent =
  | { name: "status"; data: { stage?: string; sources?: string[]; tool?: string } }
  | { name: "text"; data: string }
  | { name: "cards"; data: { items: AssistantCard[]; comparison: boolean } }
  | { name: "proposal"; data: AssistantProposal }
  | { name: "action"; data: unknown }
  | { name: "notice"; data: { code: string; reason?: string } }
  | { name: "done"; data: { mode: "model" | "fallback" | "handover"; product_ids: string[]; sources: string[]; turn_id: string } };

const eventNames = new Set(["status", "text", "cards", "proposal", "action", "notice", "done"]);

export async function readAssistant(response: Response, show: (event: AssistantEvent) => void) {
  if (!response.ok) {
    if (response.status === 409 && (await response.json()).detail === "bot_paused") throw new Error("bot_paused");
    throw new Error(response.status === 429 ? "too_many" : "assistant_unavailable");
  }
  if (!response.body || !response.headers.get("content-type")?.startsWith("text/event-stream")) {
    throw new Error("expected_event_stream");
  }
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  let finished = false;
  try {
    while (!finished) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += value;
      const frames = buffer.split(/\r?\n\r?\n/);
      buffer = frames.pop() ?? "";
      for (const frame of frames) {
        const lines = frame.split(/\r?\n/);
        const name = lines.find((line) => line.startsWith("event:"))?.slice(6).trim();
        if (name === "error") throw new Error("assistant_error");
        if (!name || !eventNames.has(name)) continue;
        const data = lines.filter((line) => line.startsWith("data:")).map((line) => line.slice(5).replace(/^ /, "")).join("\n");
        if (!data) continue;
        show({ name, data: JSON.parse(data) } as AssistantEvent);
        if (name === "done") { finished = true; break; }
      }
    }
    if (!finished) throw new Error("assistant_interrupted");
  } finally {
    await reader.cancel().catch(() => undefined);
    reader.releaseLock();
  }
}
