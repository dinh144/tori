declare global {
  interface Window {
    __TAURI__?: { core: { invoke<T>(command: string, args?: Record<string, unknown>): Promise<T> } };
  }
}

export function counterTransport(path: string, options: RequestInit | undefined, quiet = false) {
  const bridge = window.__TAURI__?.core;
  if (!bridge) throw new Error("Counter transport unavailable");
  if (options?.body != null && typeof options.body !== "string") throw new Error("Expected a JSON body");
  options?.signal?.throwIfAborted();
  return bridge.invoke<{ status: number; body: unknown }>("counter_request", {
    path,
    method: options?.method ?? "GET",
    body: options?.body ?? null,
    saleKey: new Headers(options?.headers).get("Idempotency-Key"),
  }).then(({ status, body }) => {
    options?.signal?.throwIfAborted();
    if (!quiet && status >= 500 && status < 600) window.dispatchEvent(new Event("counter-offline"));
    return new Response(status === 204 ? null : JSON.stringify(body), { status });
  }, (failure: unknown) => {
    if (!quiet && failure === "connection" && !options?.signal?.aborted) window.dispatchEvent(new Event("counter-offline"));
    throw failure;
  });
}
