declare global {
  interface Window { early?: { address: string; answer: Promise<Response | void> } }
}

/** fetch, but the first request for the address that public/theme.js asked for gets that answer. Without one it asks again. */
export async function ask(address: string, options: RequestInit) {
  const { early } = window;
  if (early?.address !== address || (options.method ?? "GET") !== "GET") return fetch(address, options);
  window.early = undefined;
  const { signal } = options;
  signal?.throwIfAborted();
  const response = await (signal ? new Promise<Response | void>((resolve, reject) => {
    const abort = () => reject(signal.reason);
    signal.addEventListener("abort", abort, { once: true });
    void early.answer.then(resolve, reject).finally(() => signal.removeEventListener("abort", abort));
  }) : early.answer);
  options.signal?.throwIfAborted();
  return response ?? fetch(address, options);
}
