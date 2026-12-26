import { useEffect, useState } from "react";

type Resource<T> = { status: "loading" } | { status: "error"; missing: boolean } | { status: "ready"; data: T };

export function useResource<T>(load: (signal: AbortSignal) => Promise<T>) {
  const [resource, setResource] = useState<Resource<T>>({ status: "loading" });
  useEffect(() => {
    const controller = new AbortController();
    setResource({ status: "loading" });
    void load(controller.signal).then(
      (data) => {
        if (!controller.signal.aborted) setResource({ status: "ready", data });
      },
      (error: unknown) => {
        if (!controller.signal.aborted) setResource({ status: "error", missing: error instanceof Response && error.status === 404 });
      },
    );
    return () => controller.abort();
  }, [load]);
  return resource;
}
