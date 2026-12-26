declare global {
  interface Window { early?: { address: string; answer: Promise<Response | void> } }
}

/** fetch, but the first request for the address that public/theme.js asked for gets that answer. Without one it asks again. */
export async function ask(address: string, options: RequestInit) {
  const { early } = window;
  if (early?.address !== address || (options.method ?? "GET") !== "GET") return fetch(address, options);
  window.early = undefined;
  const response = await early.answer;
  options.signal?.throwIfAborted();
  return response ?? fetch(address, options);
}
