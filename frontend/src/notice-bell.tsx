import { Bell } from "lucide-react";
import { Suspense, useCallback, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { useLocation } from "react-router";
import type { Locale } from "./api";
import { Button } from "./components/ui/button";
import { lazyPage, PartBoundary, ReloadButton } from "./lazy-page";
import type { Notices } from "./notices";
import { setShopSoundSession, shopSoundSessionChange } from "./shop-sound";
import "./notices.css";

const CustomerNotices = lazyPage(async () => (await import("./notices")).CustomerNotices);

export function NoticeBell({ locale, children }: {
  locale: Locale; children: (bell: ReactNode, menuItem: ReactNode) => ReactNode;
}) {
  const vi = locale === "vi";
  const { pathname } = useLocation();
  const [data, setData] = useState<Notices>(null);
  const [failed, setFailed] = useState(false);
  const [loading, setLoading] = useState(false);
  const [open, setOpen] = useState(false);
  const asked = useRef<AbortController>(null);
  const trigger = useRef<HTMLElement>(null);
  const title = useRef<HTMLHeadingElement>(null);
  useLayoutEffect(() => { if (open) title.current?.focus(); }, [open]);
  const load = useCallback(() => {
    asked.current?.abort();
    const controller = asked.current = new AbortController();
    setLoading(true);
    void fetch("/api/me/notices", { signal: controller.signal, cache: "no-store", referrerPolicy: "no-referrer" }).then(async (answer) => {
      const refused = answer.status === 401 || answer.status === 403;
      if (!answer.ok && !refused) throw new Error("Notices unavailable");
      const notices = refused ? null : await answer.json() as Notices;
      if (controller.signal.aborted) return;
      setShopSoundSession(!refused && answer.headers.get("X-Tori-Shop-Sound") === "on");
      setData(notices);
      setFailed(false);
      if (!notices) setOpen(false);
    }).catch(() => {
      if (controller.signal.aborted) return;
      setShopSoundSession(false);
      setData(null);
      setFailed(true);
    }).finally(() => {
      if (!controller.signal.aborted) setLoading(false);
    });
  }, []);
  useLayoutEffect(() => {
    setOpen(false);
    setData(null);
    setFailed(false);
    load();
  }, [load, pathname]);
  useEffect(() => {
    const refocus = () => { setShopSoundSession(false); load(); };
    const sessionChanged = () => { setData(null); setFailed(false); setOpen(false); load(); };
    window.addEventListener("focus", refocus);
    window.addEventListener(shopSoundSessionChange, sessionChanged);
    return () => {
      window.removeEventListener("focus", refocus);
      window.removeEventListener(shopSoundSessionChange, sessionChanged);
      asked.current?.abort();
    };
  }, [load]);

  function close(restore = true) {
    setOpen(false);
    if (restore) trigger.current?.focus();
  }

  const label = vi ? "Thông báo" : "Notifications";
  const unread = data?.unread ?? 0;
  const name = unread ? `${label}, ${unread} ${vi ? "chưa đọc" : "unread"}` : label;
  const button = (menu: boolean) => (data || failed) && <button type="button" className="bell"
    role={menu ? "menuitem" : undefined} aria-controls="notices" aria-expanded={open} aria-label={name}
    onClick={(event) => {
      trigger.current = menu ? document.getElementById("phone-menu-trigger") : event.currentTarget;
      setOpen(!open);
    }}>
    <Bell aria-hidden="true" />
    {menu && label}
    {!!unread && <span aria-hidden="true">{unread}</span>}
  </button>;

  return <>
    {children(button(false), button(true))}
    <div id="notices" className="notices" hidden={!open}>
      {open && <div role="dialog" aria-labelledby="notices-title" onKeyDown={(event) => {
        if (event.key === "Escape") { event.preventDefault(); close(); }
      }}>
        <div className="notices-heading">
          <h2 id="notices-title" ref={title} tabIndex={-1}>{label}</h2>
          <Button variant="ghost" onClick={() => close()}>{vi ? "Đóng" : "Close"}</Button>
        </div>
        <PartBoundary message={<>{vi ? "Không tải được thông báo." : "Couldn’t load notifications."}{" "}<ReloadButton locale={locale} /></>}>
          <Suspense fallback={<p role="status">{vi ? "Đang tải thông báo…" : "Loading notifications…"}</p>}>
            <CustomerNotices locale={locale} data={data} setData={setData} cancel={() => asked.current?.abort()}
              close={close} load={load} loadFailed={failed} loading={loading} />
          </Suspense>
        </PartBoundary>
      </div>}
    </div>
  </>;
}
