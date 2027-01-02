import type { Locale } from "./api";
import { WaitButton } from "./states";
import "./counter.css";

/** The link of the counter app to the shop. The browser has none and goes by the network alone. */
export type Connection = { lost: boolean; busy: boolean; retry: () => void };

export function ConnectionLost({ locale, cart = false, busy, retry }: { locale: Locale; cart?: boolean; busy: boolean; retry: () => void }) {
  const vi = locale === "vi";
  return <section className="admin-panel counter-lost">
    <div role="alert">
      <h2>{cart ? vi ? "Mất kết nối" : "Connection lost" : vi ? "Không kết nối được với cửa hàng" : "Cannot reach the shop"}</h2>
      <p>{cart ? vi ? "Không nhận tiền. Giỏ hàng vẫn ở đây." : "Do not take cash. Your cart is still here."
        : vi ? "Không nhận tiền. Hãy kiểm tra mạng." : "Do not take cash. Check your connection."}</p>
    </div>
    <WaitButton type="button" busy={busy} onClick={retry}>{vi ? "Kết nối lại" : "Reconnect"}</WaitButton>
  </section>;
}
