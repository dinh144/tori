import { useCallback, useEffect, useRef, useState } from "react";
import { useLocation } from "react-router";
import type { Locale } from "./api";
import { extraPart } from "./lazy-page";
import type { Notices } from "./notices";
import { request } from "./staff-request";

const CustomerBell = extraPart(async () => (await import("./notices")).CustomerBell);

export function NoticeBell({ locale }: { locale: Locale }) {
  const { pathname } = useLocation();
  const [data, setData] = useState<Notices>(null);
  const asked = useRef<AbortController>(null);
  const load = useCallback(() => {
    asked.current?.abort();
    const controller = asked.current = new AbortController();
    request<Notices>("/me/notices", { signal: controller.signal }).then((answer) => {
      if (!controller.signal.aborted) setData(answer);
    }, () => {});
  }, []);
  useEffect(load, [load, pathname]);
  useEffect(() => {
    window.addEventListener("focus", load);
    return () => { window.removeEventListener("focus", load); asked.current?.abort(); };
  }, [load]);

  return data && <CustomerBell locale={locale} data={data} setData={setData} cancel={() => asked.current?.abort()} load={load} />;
}
