import { Link } from "react-router";
import type { Locale } from "./api";

/** What a bike from Tori brings later on. The full rules are on /terms. */
export function Ownership({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  return <section className="product-facts" aria-labelledby="ownership-heading">
    <h2 id="ownership-heading">{vi ? "Khi có xe Tori." : "Owning a Tori bike."}</h2>
    <div>
      <p>{vi ? "Mỗi xe mua tại Tori được một lần bảo dưỡng miễn phí tại xưởng trong năm đầu kể từ ngày nhận xe. Đăng nhập rồi đặt lịch ở trang đơn hàng." : "Each bike bought at Tori gets one free workshop service in the first year after you receive it. Sign in and book it on the order page."} <Link className="link" to="/account">{vi ? "Xem đơn hàng của bạn" : "See your orders"}</Link></p>
      <p>{vi ? "Có xe cũ? Đăng nhập và gửi 1–3 ảnh, cửa hàng sẽ báo khoản thu cũ để trừ vào giá xe trên một đơn nhận tại cửa hàng." : "Have an old bike? Sign in and send 1–3 photos. The store quotes a credit towards the bikes on one store pickup order."} <Link className="link" to="/account/trade-in">{vi ? "Gửi xe cũ" : "Trade in a bike"}</Link> · <Link className="link" to="/terms">{vi ? "Điều khoản" : "Terms"}</Link></p>
    </div>
  </section>;
}
