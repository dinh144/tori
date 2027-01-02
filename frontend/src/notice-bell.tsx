import { useCallback, useEffect, useRef, useState } from "react";
import { useLocation } from "react-router";
import type { Locale } from "./api";
import { extraPart } from "./lazy-page";
import type { Notices } from "./notices";
import { setShopSoundSession, shopSoundSessionChange } from "./shop-sound";

const CustomerBell = extraPart(async () => (await import("./notices")).CustomerBell);

export function NoticeBell({ locale }: { locale: Locale }) {
  const { pathname } = useLocation();
  const [data, setData] = useState<Notices>(null);
  const asked = useRef<AbortController>(null);
  const load = useCallback(() => {
    asked.current?.abort();
    const controller = asked.current = new AbortController();
    void fetch("/api/me/notices", { signal: controller.signal, cache: "no-store", referrerPolicy: "no-referrer" }).then(async (answer) => {
      if (!answer.ok) throw new Error("Notices unavailable");
      const notices = await answer.json() as Notices;
      if (controller.signal.aborted) return;
      setShopSoundSession(answer.headers.get("X-Tori-Shop-Sound") === "on");
      setData(notices);
    }).catch(() => {
      if (!controller.signal.aborted) setShopSoundSession(false);
    });
  }, []);
  useEffect(load, [load, pathname]);
  useEffect(() => {
    const refocus = () => { setShopSoundSession(false); load(); };
    window.addEventListener("focus", refocus);
    window.addEventListener(shopSoundSessionChange, load);
    return () => {
      window.removeEventListener("focus", refocus);
      window.removeEventListener(shopSoundSessionChange, load);
      asked.current?.abort();
    };
  }, [load]);

  return data && <CustomerBell locale={locale} data={data} setData={setData} cancel={() => asked.current?.abort()} load={load} />;
}
