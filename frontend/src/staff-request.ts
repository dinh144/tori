import { useEffect, useState } from "react";

export class RequestError extends Error {
  constructor(readonly status: number, readonly code?: string) {
    super(`HTTP ${status}`);
  }
}

export async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const headers = new Headers(options?.headers);
  headers.set("Accept", "application/json");
  if (options?.body) headers.set("Content-Type", "application/json");
  const response = await fetch(`/api${path}`, { ...options, headers });
  if (!response.ok) {
    const code = (await response.json().catch(() => null))?.detail?.code;
    throw new RequestError(response.status, typeof code === "string" ? code : undefined);
  }
  return response.status === 204 ? undefined as T : response.json() as Promise<T>;
}

export function useAdminData<T>(path: string | null) {
  const [result, setResult] = useState<{ path: string; asked: string; data?: T; error?: number }>();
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
  }, [path]);
  return {
    data: result?.path === same ? result.data : undefined,
    error: result?.path === same && result.error !== undefined,
    /** The HTTP status of the error; 0 without an answer. */
    status: result?.path === same ? result.error : undefined,
    /** The page shows the answer to an older `v` while the new one is on its way: its revisions may be out of date. */
    refreshing: result?.path === same && result.asked !== path,
    setData: (data: T) => { if (path !== null) setResult({ path: same!, asked: path, data }); },
  };
}
