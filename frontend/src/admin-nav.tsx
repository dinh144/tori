import { MenuIcon } from "lucide-react";
import { useState } from "react";
import { Link, NavLink } from "react-router";
import type { Locale } from "./api";
import { Button } from "./components/ui/button";
import { Sheet, SheetClose, SheetContent, SheetHeader, SheetTitle, SheetTrigger } from "./components/ui/sheet";

type Item = [path: string, vi: string, en: string, adminOnly?: boolean];

const groups: { vi: string; en: string; items: Item[] }[] = [
  { vi: "Bán hàng", en: "Sales", items: [
    ["orders", "Đơn hàng", "Orders"],
    ["counter", "Bán tại quầy", "Counter sales"],
    ["pickup-queue", "Hàng chờ nhận tại cửa hàng", "Pickup queue"],
    ["pickup-calendar", "Lịch nhận hàng", "Pickup calendar"],
    ["returns", "Trả và đổi hàng", "Returns and exchanges"],
    ["support", "Hỗ trợ", "Support"],
  ] },
  { vi: "Xưởng", en: "Workshop", items: [
    ["workshop/assessments", "Lịch hẹn miễn phí", "Free visits"],
    ["workshop-calendar", "Lịch xưởng", "Workshop calendar"],
    ["trade-ins", "Thu cũ đổi mới", "Trade-ins"],
    ["services", "Dịch vụ xưởng", "Workshop services", true],
  ] },
  { vi: "Kho và giao hàng", en: "Stock and delivery", items: [
    ["stock", "Kho hàng", "Inventory"],
    ["delivery-areas", "Khu vực giao hàng", "Delivery areas"],
    ["delivery-fees", "Phí giao hàng", "Delivery fees"],
  ] },
  { vi: "Hàng bán và nội dung", en: "Products and content", items: [
    ["products", "Sản phẩm", "Products"],
    ["categories", "Danh mục sản phẩm", "Product categories", true],
    ["brands", "Thương hiệu & nhãn", "Brands & tags", true],
    ["size-rules", "Quy tắc chọn cỡ", "Size rules", true],
    ["hotspots", "Điểm bấm 3D", "3D hotspots", true],
    ["fit-evidence", "Bằng chứng tương thích", "Fit evidence", true],
    ["discounts", "Mã giảm giá", "Discounts", true],
    ["price-suggestions", "Gợi ý giá", "Price suggestions", true],
    ["rewards", "Điểm thưởng", "Rewards", true],
    ["journal", "Nhật ký", "Journal", true],
    ["reviews", "Đánh giá", "Reviews", true],
    ["launch", "Bình chọn", "Voting", true],
    ["builds", "Xe của khách", "Customer builds"],
    ["rides", "Đạp chung", "Group rides"],
    ["community", "Hỏi đáp và báo cáo", "Questions and reports"],
  ] },
  { vi: "Quản lý", en: "Management", items: [
    ["revenue", "Doanh thu", "Revenue", true],
    ["reconciliation", "Đối soát thanh toán", "Payment reconciliation", true],
    ["workshop-report", "Báo cáo xưởng", "Workshop report", true],
    ["refunds", "Khoản hoàn tiền bị giữ", "Held refunds", true],
    ["mail-failures", "Thư gửi thất bại", "Failed email", true],
    ["forecast", "Dự báo bán hàng", "Sales forecast", true],
    ["users", "Người dùng", "Users", true],
    ["account-deletions", "Yêu cầu xóa tài khoản", "Account deletions", true],
    ["assistant", "Trợ lý AI", "AI assistant", true],
    ["knowledge", "Dạy trợ lý", "Teach the assistant", true],
    ["audit", "Nhật ký thay đổi", "Change log", true],
    ["csv", "Dữ liệu CSV", "CSV data"],
  ] },
];

/** The menu name of the page at this address. */
export function pageName(address: string, locale: Locale) {
  const path = address.replace("/admin/", "").replace(/\?.*/, "");
  return groups.flatMap(({ items }) => items).find(([item]) => item === path)?.[locale === "vi" ? 1 : 2];
}

type Props = { locale: Locale; role: string | undefined; counts: Record<string, number | undefined> };

/** The pages this role may open. `close` runs when one is chosen. */
export function AdminNav({ locale, role, counts, close }: Props & { close?: () => void }) {
  const vi = locale === "vi";
  const admin = role === "admin";
  return <nav className="admin-nav" aria-label={vi ? "Quản trị" : "Administration"}>
    {(admin || role === "staff") && groups.map((group) => {
      const items = group.items.filter(([, , , adminOnly]) => admin || !adminOnly);
      return !!items.length && <div key={group.en}>
        <p aria-hidden="true">{group[locale]}</p>
        <ul aria-label={group[locale]}>{items.map(([path, viName, enName]) => <li key={path}>
          <NavLink to={`/admin/${path}`} onClick={close}>{vi ? viName : enName}
            {!!counts[path] && <>{" "}<span className="admin-count">{counts[path]}<span className="sr-only">{vi ? " việc đang chờ" : " waiting"}</span></span></>}
          </NavLink>
        </li>)}</ul>
      </div>;
    })}
    <Link to="/">{vi ? "Cửa hàng" : "View shop"} ↗</Link>
  </nav>;
}

/** The same pages behind a button, for screens without room for a side column. */
export function AdminMenu(props: Props) {
  const [open, setOpen] = useState(false);
  const vi = props.locale === "vi";
  return <Sheet open={open} onOpenChange={setOpen}>
    <SheetTrigger render={<Button variant="outline" className="admin-menu" />}><MenuIcon aria-hidden="true" />{vi ? "Mở menu" : "Open menu"}</SheetTrigger>
    <SheetContent side="left" className="admin-drawer">
      <SheetHeader>
        <SheetTitle>{vi ? "Quản trị" : "Administration"}</SheetTitle>
        <SheetClose render={<Button variant="outline" />}>{vi ? "Đóng" : "Close"}</SheetClose>
      </SheetHeader>
      <AdminNav {...props} close={() => setOpen(false)} />
    </SheetContent>
  </Sheet>;
}
