import { useEffect, useState } from "react";
import { ask } from "./early";
import { counterTransport } from "./counter-transport";

export class RequestError extends Error {
  constructor(
    readonly status: number,
    readonly code?: string,
    readonly detail?: Record<string, unknown>,
  ) {
    super(`HTTP ${status}`);
  }
}

export async function requestError(response: Response) {
  const raw = (await response.json().catch(() => null))?.detail;
  const detail = raw && typeof raw === "object" && !Array.isArray(raw)
    ? raw as Record<string, unknown>
    : undefined;
  const code = typeof detail?.code === "string" ? detail.code : undefined;
  return new RequestError(response.status, code, detail);
}

export async function request<T>(path: string, options?: RequestInit, quiet = false): Promise<T> {
  const headers = new Headers(options?.headers);
  headers.set("Accept", "application/json");
  if (options?.body) headers.set("Content-Type", "application/json");
  const response = import.meta.env.MODE === "counter"
    ? await counterTransport(path, options, quiet)
    : await ask(`/api${path}`, { ...options, headers });
  if (!response.ok) throw await requestError(response);
  return response.status === 204 ? undefined as T : response.json() as Promise<T>;
}

export function useAdminData<T>(path: string | null) {
  const [result, setResult] = useState<{ path: string; asked: string; data?: T; error?: number }>();
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    if (import.meta.env.MODE !== "counter" || path === null) return;
    const refresh = () => setRetry((version) => version + 1);
    window.addEventListener("counter-retry", refresh);
    return () => window.removeEventListener("counter-retry", refresh);
  }, [path]);
  // `v` only asks for the same data again, so what is on the page stays until the answer comes.
  const same = path?.replace(/[?&]v=\d+$/, "") ?? null;
  useEffect(() => {
    if (path === null) return;
    const controller = new AbortController();
    void request<T>(path, { signal: controller.signal }).then((data) => {
      if (!controller.signal.aborted) setResult({ path: same!, asked: path, data });
    }, (failure: unknown) => {
      if (!controller.signal.aborted) setResult({ path: same!, asked: path, error: failure instanceof RequestError ? failure.status : 0 });
    });
    return () => controller.abort();
  }, [path, retry]);
  return {
    data: result?.path === same ? result.data : undefined,
    error: result?.path === same && result.error !== undefined,
    /** The HTTP status of the error; 0 without an answer. */
    status: result?.path === same ? result.error : undefined,
    /** The page shows the answer to an older `v` while the new one is on its way: its revisions may be out of date. */
    refreshing: result?.path === same && result.asked !== path,
    /** Asks the same address again; the counter app refuses a query where the shop defines none. */
    retry: () => setRetry((version) => version + 1),
    setData: (data: T) => { if (path !== null) setResult({ path: same!, asked: path, data }); },
  };
}
