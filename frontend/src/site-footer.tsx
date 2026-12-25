import { Link } from "react-router";
import type { Locale } from "./api";
import { PointerControl } from "./bird-controls";
import { BrandLink } from "./bird-mark";
import { policyLinks } from "./policy-links";

const links = [
  ["bench", { vi: "Ráp thử", en: "Ride Bench" }],
  ["fit", { vi: "Tìm cỡ xe", en: "Find my fit" }],
  ["compare", { vi: "So sánh xe", en: "Compare bikes" }],
  ["launch", { vi: "Bình chọn", en: "Vote" }],
  ["me/bikes", { vi: "Xe của tôi", en: "My bikes" }],
  ["journal", { vi: "Nhật ký", en: "Journal" }],
  ["faq", { vi: "Câu hỏi thường gặp", en: "FAQ" }],
  ...policyLinks,
] as const;

export function SiteFooter({ admin = false, locale = "vi" }: { admin?: boolean; locale?: Locale }) {
  const notice = <p><strong>{locale === "vi"
    ? "Đồ án môn học của sinh viên. Không bán hàng thật, thanh toán ở chế độ thử."
    : "Student coursework. Nothing is really sold; payments run in test mode."}</strong></p>;
  if (admin) return <footer className="site-footer"><BrandLink to="/admin" logo={false} />{notice}</footer>;
  return <footer className="site-footer">
    <div className="footer-links">
      <BrandLink to="/" logo={false} />
      {links.map(([path, name]) => <Link key={path} to={`/${path}`}>{name[locale]}</Link>)}
      <PointerControl locale={locale} />
    </div>
    {notice}
    <p>{locale === "vi"
      ? "Giá có dấu ≈ được quy đổi từ giá hãng công bố ở nước ngoài, chưa gồm thuế và vận chuyển. Ảnh sản phẩm của các hãng."
      : "Prices marked ≈ are converted from the maker’s price abroad, before tax and shipping. Product photos belong to the brands."}</p>
  </footer>;
}
