import { Bell } from "lucide-react";
import { useRef, useState, type Dispatch, type SetStateAction } from "react";
import { createPortal } from "react-dom";
import { Link, useNavigate } from "react-router";
import { orderCode } from "./api";
import type { Locale } from "./api";
import { Button } from "./components/ui/button";
import { request, RequestError } from "./staff-request";
import "./notices.css";

type Notice = { id: string; kind: string; reference: string | null; created_at: string; read: boolean };
export type Notices = { unread: number; items: Notice[] } | null;

const order = (vi: string, en: string) => ({ vi: (code: string) => `Đơn ${code}: ${vi}`, en: (code: string) => `Order ${code}: ${en}`, path: (id: string) => `/orders/${id}` });
const page = (vi: string, en: string, path: (id: string) => string) => ({ vi: () => vi, en: () => en, path });

// One entry for each kind in backend/tori/notices.py.
const kinds: Record<string, { vi: (code: string) => string; en: (code: string) => string; path: (id: string) => string }> = {
  order_confirmed: order("đã được xác nhận", "confirmed"),
  order_shipped: order("hàng đã được gửi đi", "on its way"),
  order_delivered: order("hàng đã giao tới", "delivered"),
  order_returned: order("cửa hàng đã nhận lại hàng", "the store got the goods back"),
  order_ready: order("hàng đã có tại cửa hàng nhận", "ready at the pickup store"),
  order_missed: order("chưa giao được một kiện hàng", "a delivery attempt missed you"),
  order_not_delivered: order("không giao được hàng", "could not be delivered"),
  order_fit_withdrawn: order("cửa hàng thu hồi xác nhận độ vừa", "a fit confirmation was withdrawn"),
  warranty_answer: order("có câu trả lời bảo hành", "answer to your warranty request"),
  support_reply: page("Cửa hàng đã trả lời tin nhắn của bạn", "The store replied to your message", () => "/support"),
  repair_quote: page("Bạn có báo giá sửa chữa mới", "You have a new repair quote", (id) => `/workshop/bookings/${id}`),
  trade_in_answer: page("Cửa hàng đã trả lời yêu cầu thu cũ đổi mới", "The store answered your trade-in request", () => "/account/trade-in"),
  build_approved: page("Xe bạn đăng đã được duyệt", "Your build was approved", () => "/launch?section=builds"),
  build_refused: page("Xe bạn đăng chưa được duyệt", "Your build was not approved", () => "/launch?section=builds"),
};
// A newer server can send a kind that this page does not know yet.
const unknown = page("Bạn có tin mới", "You have news", () => "/account");

/** The bell of a signed-in customer; guests and staff get nothing. */
export function CustomerBell({ locale, data, setData, cancel, load }: {
  locale: Locale; data: NonNullable<Notices>; setData: Dispatch<SetStateAction<Notices>>; cancel: () => void; load: () => void;
}) {
  const vi = locale === "vi";
  const navigate = useNavigate();
  const [fresh, setFresh] = useState<string[]>([]);
  const [failed, setFailed] = useState(false);
  const panel = useRef<HTMLDivElement>(null);
  const title = useRef<HTMLHeadingElement>(null);

  const label = vi ? "Thông báo" : "Notifications";

  function read(ids: string[]) {
    if (!ids.length) return;
    setFailed(false);
    // An answer on its way was asked before this and would bring the count back.
    cancel();
    setData((now) => now && { unread: now.items.filter((one) => !one.read && !ids.includes(one.id)).length, items: now.items.map((one) => ids.includes(one.id) ? { ...one, read: true } : one) });
    request("/me/notices/read", { method: "POST", body: JSON.stringify({ ids }) }).catch((failure: unknown) => {
      if (failure instanceof RequestError && failure.status === 401) {
        panel.current?.hidePopover();
        setData(null);
        void navigate("/account/login");
      } else {
        setFailed(true);
        load();
      }
    });
  }

  return <>
    <button type="button" className="bell" popoverTarget="notices" aria-label={data.unread ? `${label}, ${data.unread} ${vi ? "chưa đọc" : "unread"}` : label}>
      <Bell aria-hidden="true" />
      {!!data.unread && <span aria-hidden="true">{data.unread}</span>}
    </button>
    {createPortal(<div ref={panel} id="notices" popover="auto" className="notices" role="dialog" aria-labelledby="notices-title"
      // Opening the list reads it; what was new stays marked until the list is closed.
      onToggle={(event) => {
        if (event.newState !== "open") return setFresh([]);
        const ids = data.items.filter((one) => !one.read).map((one) => one.id);
        setFresh(ids);
        read(ids);
        title.current?.focus();
      }}>
      <h2 id="notices-title" ref={title} tabIndex={-1}>{label}</h2>
      {failed && <p role="alert">{vi ? "Chưa đánh dấu được là đã đọc. Hãy thử lại." : "Could not mark as read. Try again."}</p>}
      <div className="toolbar">
        {!!data.items.length && <Button variant="outline" onClick={() => { setFresh([]); read(data.items.map((one) => one.id)); title.current?.focus(); }}>{vi ? "Đánh dấu đã đọc tất cả" : "Mark all as read"}</Button>}
        <Button variant="outline" onClick={() => panel.current?.hidePopover()}>{vi ? "Đóng" : "Close"}</Button>
      </div>
      {data.items.length ? <ul>
        {data.items.map((one) => {
          const words = kinds[one.kind] ?? unknown;
          const isNew = fresh.includes(one.id) || !one.read;
          return <li key={one.id} data-new={isNew || undefined}>
            <Link to={words.path(one.reference ?? "")} onClick={() => { panel.current?.hidePopover(); read([one.id]); }}>
              {words[locale](orderCode(one.reference ?? ""))}{isNew && <span className="sr-only">{vi ? " (mới)" : " (new)"}</span>}
            </Link>
            <small>{new Date(one.created_at).toLocaleString(vi ? "vi-VN" : "en-US", { day: "numeric", month: "numeric", hour: "2-digit", minute: "2-digit", timeZone: "Asia/Ho_Chi_Minh" })}</small>
          </li>;
        })}
      </ul> : <p>{vi ? "Chưa có thông báo." : "No notifications yet."}</p>}
    </div>, document.body)}
  </>;
}
