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
  const [result, setResult] = useState<{ path: string; data?: T; error?: boolean }>();
  useEffect(() => {
    if (path === null) return;
    const controller = new AbortController();
    void request<T>(path, { signal: controller.signal }).then((data) => {
      if (!controller.signal.aborted) setResult({ path, data });
    }, () => {
      if (!controller.signal.aborted) setResult({ path, error: true });
    });
    return () => controller.abort();
  }, [path]);
  return {
    data: result?.path === path ? result.data : undefined,
    error: result?.path === path && result.error,
    setData: (data: T) => { if (path !== null) setResult({ path, data }); },
  };
}
