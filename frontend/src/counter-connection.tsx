import { useState } from "react";
import type { Locale } from "./api";
import { WaitButton } from "./states";
import "./counter.css";

/** The link of the counter app to the shop. The browser has none and goes by the network alone. */
export type Connection = { lost: boolean; busy: boolean; retry: () => void };

export function ConnectionLost({ locale, cart = false, busy, retry }: { locale: Locale; cart?: boolean; busy: boolean; retry: () => void }) {
  const vi = locale === "vi";
  const [tried, setTried] = useState(false);
  return <section className="admin-panel counter-lost">
    <div role="alert">
      <h2>{cart ? vi ? "Mất kết nối" : "Connection lost" : vi ? "Không kết nối được với cửa hàng" : "Cannot reach the shop"}</h2>
      <p>{cart ? vi ? "Không nhận tiền. Giỏ hàng vẫn ở đây." : "Do not take cash. Your cart is still here."
        : vi ? "Không nhận tiền. Hãy kiểm tra mạng." : "Do not take cash. Check your connection."}</p>
    </div>
    <WaitButton type="button" busy={busy} onClick={() => { setTried(true); retry(); }}>{vi ? "Kết nối lại" : "Reconnect"}</WaitButton>
    {/* Still here after a try: it failed. */}
    {tried && !busy && <p role="alert">{vi ? "Vẫn chưa kết nối được. Hãy thử lại." : "Still no connection. Try again."}</p>}
  </section>;
}
