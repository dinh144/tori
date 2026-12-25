import type { Page } from "@playwright/test";

type Server = { asked: Record<string, unknown>[]; hear: (name: string | null, data?: unknown) => void };

/** The server's side of the conversation, event by event and when the test says so. */
export async function chatServer(page: Page) {
  await page.addInitScript(() => {
    const real = window.fetch.bind(window);
    const asked: unknown[] = [];
    Object.assign(window, { asked });
    window.fetch = (input, init) => {
      if (input !== "/api/chat/stream") return real(input, init);
      asked.push(JSON.parse(String(init?.body)));
      const body = new ReadableStream<Uint8Array>({
        start(line) {
          init?.signal?.addEventListener("abort", () => {
            document.documentElement.dataset.aiAborted = "true";
            line.error(init.signal?.reason);
          }, { once: true });
          Object.assign(window, {
            hear: (name: string | null, data: unknown) => {
              if (!name) return line.close();
              // In two pieces, as a network may deliver it.
              const bytes = new TextEncoder().encode(`event: ${name}\r\ndata: ${JSON.stringify(data)}\r\n\r\n`);
              line.enqueue(bytes.slice(0, bytes.length / 2));
              line.enqueue(bytes.slice(bytes.length / 2));
            },
          });
        },
      });
      return Promise.resolve(new Response(body, { headers: { "content-type": "text/event-stream" } }));
    };
  });
  return {
    hear: (name: string | null, data?: unknown) => page.evaluate(([event, value]) =>
      (window as unknown as Server).hear(event as string | null, value), [name, data]),
    asked: () => page.evaluate(() => (window as unknown as Server).asked),
  };
}

export const done = { mode: "model", product_ids: [] as string[], sources: [] as string[], turn_id: "turn-1" };
