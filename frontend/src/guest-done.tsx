import { useEffect, useState } from "react";
import { useNavigate } from "react-router";
import { ShopApiError, shopRequest } from "./api";
import type { Locale } from "./api";
import { useCart } from "./cart";
import { useChat } from "./chat";
import { clearDraft } from "./checkout-draft";
import { clearRecentlyViewed } from "./recently-viewed";
import { ConfirmButton } from "./confirm-button";

/** For a guest on a shared computer: the sign-out call also ends guest access. */
export function GuestDone({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const { invalidate } = useCart();
  const { forget } = useChat();
  const navigate = useNavigate();
  const [guest, setGuest] = useState(false);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let active = true;
    void shopRequest("/me").catch((error: unknown) => {
      if (active) setGuest(error instanceof ShopApiError && error.status === 401);
    });
    return () => { active = false; };
  }, []);

  async function end() {
    setBusy(true);
    setFailed(false);
    try {
      if (!(await fetch("/api/logout", { method: "POST" })).ok) throw new Error();
      clearDraft();
      clearRecentlyViewed();
      invalidate();
      forget(false); // The server has ended its part of the talk.
      navigate("/", { replace: true, state: { guestDone: true } });
    } catch {
      setFailed(true);
      setBusy(false);
    }
  }

  if (!guest) return null;
  return <div className="mt-3">
    <ConfirmButton locale={locale} disabled={busy} onConfirm={() => void end()}
      label={vi ? "Xong trên máy này" : "Done on this computer"}
      title={vi ? "Xong trên máy này?" : "Done on this computer?"}
      text={vi ? "Trình duyệt này sẽ quên đơn hàng, lịch hẹn và giỏ hàng của bạn. Đơn hàng mở lại được bằng mã đơn và email đã đặt. Lịch hẹn miễn phí (đánh giá sửa chữa, đạp thử xe, bảo dưỡng năm đầu) sẽ không mở lại được trên web, khi cần bạn hãy liên hệ cửa hàng."
        : "This browser will forget your orders, visits and cart. You can reopen an order with its order ID and your email. A free visit (repair assessment, test ride or first-year service) cannot be reopened online, so ask the store if you need it."} />
    {failed && <p role="alert">{vi ? "Chưa kết thúc được. Hãy thử lại." : "Could not finish. Please try again."}</p>}
  </div>;
}
