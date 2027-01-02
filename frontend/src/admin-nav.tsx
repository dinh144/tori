import { Boxes, ChevronDown, ClipboardList, LayoutDashboard, LifeBuoy, Menu, Package, PanelLeft, RotateCcw, Search, Settings, ShoppingBag, Store, Truck, Wrench, X } from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link, NavLink, useLocation, useNavigate } from "react-router";
import { orderCode, type Locale } from "./api";
import { BrandLink } from "./bird-mark";
import { Badge } from "./components/ui/badge";
import { Breadcrumb, BreadcrumbItem, BreadcrumbLink, BreadcrumbList, BreadcrumbPage, BreadcrumbSeparator } from "./components/ui/breadcrumb";
import { Command, CommandDialog, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList } from "./components/ui/command";
import { Sidebar, SidebarContent, SidebarHeader, SidebarMenu, SidebarMenuButton, SidebarMenuItem, useSidebar } from "./components/ui/sidebar";
import { useAdminData } from "./staff-request";

type Item = [path: string, vi: string, en: string, adminOnly?: boolean];

const groups: { vi: string; en: string; items: Item[] }[] = [
  { vi: "Hằng ngày", en: "Daily", items: [
    ["", "Tổng quan", "Overview"],
    ["orders", "Đơn hàng", "Orders"],
    ["counter", "Bán tại quầy", "Counter sales"],
    ["pickup-queue", "Hàng chờ nhận tại cửa hàng", "Pickup queue"],
    ["products", "Sản phẩm", "Products"],
    ["stock", "Kho hàng", "Inventory"],
    ["returns", "Trả và đổi hàng", "Returns and exchanges"],
    ["support", "Hỗ trợ", "Support"],
  ] },
  { vi: "Bán hàng", en: "Sales", items: [
    ["pickup-calendar", "Lịch nhận hàng", "Pickup calendar"],
  ] },
  { vi: "Xưởng", en: "Workshop", items: [
    ["workshop/assessments", "Lịch hẹn miễn phí", "Free visits"],
    ["workshop-calendar", "Lịch xưởng", "Workshop calendar"],
    ["trade-ins", "Thu cũ đổi mới", "Trade-ins"],
    ["services", "Dịch vụ xưởng", "Workshop services", true],
  ] },
  { vi: "Kho và giao hàng", en: "Stock and delivery", items: [
    ["delivery-areas", "Khu vực giao hàng", "Delivery areas"],
    ["delivery-fees", "Phí giao hàng", "Delivery fees"],
  ] },
  { vi: "Hàng bán và nội dung", en: "Products and content", items: [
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
  const path = address.replace(/^\/admin\/?/, "").replace(/\?.*/, "");
  return groups.flatMap(({ items }) => items).find(([item]) => item === path)?.[locale === "vi" ? 1 : 2];
}

type Props = { locale: Locale; role: string | undefined; counts: Record<string, number | undefined>; account: ReactNode; accountSettings: ReactNode };

const dailyIcons = [LayoutDashboard, ClipboardList, Store, ShoppingBag, Package, Boxes, RotateCcw, LifeBuoy];
const groupIcons = [ShoppingBag, Wrench, Truck, Package, Settings];
const address = (path: string) => path ? "/admin/" + path : "/admin";

export function pagesFor(role?: string) {
  if (role !== "admin" && role !== "staff") return [];
  return groups.map(group => ({ ...group, items: group.items.filter(item => role === "admin" || (!!item[0] && !item[3])) }));
}

function PageSearch({ pages, locale }: { pages: Item[]; locale: Locale }) {
  const vi = locale === "vi";
  const [open, setOpen] = useState(false);
  const [value, setValue] = useState("");
  const [term, setTerm] = useState("");
  const navigate = useNavigate();
  const { setOpenMobile } = useSidebar();
  const label = vi ? "Tìm trang hoặc đơn hàng" : "Find a page or order";
  function toggle(next: boolean) {
    setOpenMobile(false);
    setOpen(next);
    setValue("");
    setTerm("");
  }
  useEffect(() => {
    function shortcut(event: KeyboardEvent) {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        toggle(!open);
      }
    }
    window.addEventListener("keydown", shortcut);
    return () => window.removeEventListener("keydown", shortcut);
  }, [open, setOpenMobile]);
  useEffect(() => {
    const timer = setTimeout(() => setTerm(value.trim()), 250);
    return () => clearTimeout(timer);
  }, [value]);
  const query = open && term && term === value.trim() ? new URLSearchParams({ q: term, limit: "6" }) : null;
  const orders = useAdminData<{ id: string; customer_name?: string; demo?: boolean }[]>(query ? "/admin/orders?" + query : null);
  function go(path: string) {
    toggle(false);
    navigate(address(path));
  }
  const fold = (word: string) => word.toLowerCase().normalize("NFD").replace(/\p{M}/gu, "").replaceAll("đ", "d");
  return <>
    <button className="desk-search" aria-label={label} aria-keyshortcuts="Control+k Meta+k" onClick={() => toggle(true)}>
      <Search aria-hidden="true" /> <span>{label}</span><kbd aria-hidden="true" />
    </button>
    <CommandDialog open={open} onOpenChange={toggle} title={label} description={vi ? "Dùng phím mũi tên để chọn." : "Use the arrow keys to select."}>
      <Command label={label} shouldFilter={false} className="desk-palette">
        <CommandInput data-autofocus="" aria-label={label} placeholder={label} value={value} maxLength={320} onValueChange={setValue} />
        <CommandList>
          <CommandEmpty>{orders.error ? (vi ? "Không tải được đơn hàng." : "Could not load orders.") : value.trim() && !orders.data ? (vi ? "Đang tìm…" : "Searching…") : (vi ? "Không có kết quả." : "No results.")}</CommandEmpty>
          <CommandGroup heading={vi ? "Trang" : "Pages"}>
            {pages.filter(item => fold(item.slice(0, 3).join(" ")).includes(fold(value.trim()))).map(([path, vn, en]) =>
              <CommandItem key={path} value={address(path)} onSelect={() => go(path)}>{vi ? vn : en}</CommandItem>)}
          </CommandGroup>
          {!!orders.data?.length && <CommandGroup heading={vi ? "Đơn hàng" : "Orders"}>
            {orders.data.map(row => <CommandItem key={row.id} value={row.id} onSelect={() => go("orders/" + encodeURIComponent(row.id))}>
              {orderCode(row.id)} {row.customer_name} {row.demo && (vi ? "Dữ liệu mẫu" : "Demo data")}
            </CommandItem>)}
          </CommandGroup>}
        </CommandList>
      </Command>
    </CommandDialog>
  </>;
}

export function AdminNav({ locale, role, counts, account, accountSettings }: Props) {
  const vi = locale === "vi";
  const { pathname } = useLocation();
  const { isMobile, open, openMobile, setOpenMobile, toggleSidebar } = useSidebar();
  const menuButton = useRef<HTMLButtonElement>(null);
  const wasOpen = useRef(false);
  useEffect(() => {
    if (openMobile) {
      const current = document.querySelector('[data-mobile="true"] [aria-current="page"]');
      current?.scrollIntoView({ block: "nearest" });
    } else if (wasOpen.current) menuButton.current?.focus();
    wasOpen.current = openMobile;
  }, [openMobile]);
  const compact = !isMobile && !open;
  const visible = pagesFor(role);
  const pages = visible.flatMap(group => group.items);
  const [folds, setFolds] = useState<Record<string, boolean>>(() => Object.fromEntries(groups.slice(1).flatMap(group => {
    const stored = localStorage.getItem("tori-admin-" + group.en);
    return stored === null ? [] : [[group.en, stored === "open"]];
  })));
  const current = pages.find(([path]) => pathname === address(path) || (path && pathname.startsWith(address(path) + "/")));
  const label = vi ? "Quản trị" : "Administration";
  return <>
    <Sidebar collapsible="icon" role="complementary" aria-label={isMobile ? (vi ? "Menu nhân viên" : "Staff menu") : label}>
      <SidebarHeader className="desk-brand">
        {isMobile ? <strong className="desk-menu-title">{vi ? "Menu nhân viên" : "Staff menu"}</strong> : <BrandLink to="/admin" />}
        {isMobile && <button onClick={() => setOpenMobile(false)} aria-label={vi ? "Đóng" : "Close"}><X /></button>}
      </SidebarHeader>
      <SidebarContent>
        <nav className="admin-nav" aria-label={label}>
          {visible.map((group, index) => {
            const GroupIcon = groupIcons[index - 1];
            const active = !!current && group.items.includes(current);
            const expanded = !index || (!compact && (active && openMobile ? true : (folds[group.en] ?? active)));
            return <div key={group.en}>
              {!!index && <button className="desk-fold" aria-expanded={expanded} title={group[locale]} aria-label={group[locale]} onClick={() => {
                if (compact) toggleSidebar();
                setFolds({ ...folds, [group.en]: !expanded });
                localStorage.setItem("tori-admin-" + group.en, expanded ? "closed" : "open");
              }}><GroupIcon aria-hidden="true" />{!compact && <>{group[locale]}<ChevronDown aria-hidden="true" /></>}</button>}
              {expanded && <SidebarMenu aria-label={group[locale]}>{group.items.map(([path, vn, en], i) => {
                const Icon = dailyIcons[i + (role === "staff" ? 1 : 0)];
                const name = vi ? vn : en;
                return <SidebarMenuItem key={path}>
                  <SidebarMenuButton render={<NavLink to={address(path)} end={!path} />} onClick={() => setOpenMobile(false)} title={name} aria-label={compact ? name : undefined}>
                    {!index && <Icon aria-hidden="true" />}{!compact && <>{name}{!!counts[path] && <>{" "}<Badge>{counts[path]}<span className="sr-only">{vi ? " việc đang chờ" : " waiting"}</span></Badge></>}</>}
                  </SidebarMenuButton>
                </SidebarMenuItem>;
              })}</SidebarMenu>}
            </div>;
          })}
          <Link to="/" title={vi ? "Cửa hàng" : "View shop"}><Store aria-hidden="true" />{!compact && (vi ? "Cửa hàng ↗" : "View shop ↗")}</Link>
        </nav>
        {isMobile && <div className="desk-admin-menu-settings">{accountSettings}</div>}
      </SidebarContent>
    </Sidebar>
    <header className="desk-bar">
      <button ref={menuButton} aria-label={isMobile ? vi ? "Mở menu" : "Open menu" : vi ? "Thu gọn hoặc mở rộng menu" : "Toggle sidebar"} aria-expanded={isMobile ? openMobile : open} onClick={toggleSidebar}>{isMobile ? <Menu /> : <PanelLeft />}</button>
      {isMobile && <div className="desk-mobile-brand"><BrandLink to="/admin" /></div>}
      <Breadcrumb aria-label={vi ? "Đường dẫn" : "Breadcrumb"}><BreadcrumbList>
        <BreadcrumbItem><BreadcrumbLink render={<Link to="/admin" />}>{label}</BreadcrumbLink></BreadcrumbItem>
        {current && <><BreadcrumbSeparator /><BreadcrumbItem><BreadcrumbPage role={undefined}>{current[vi ? 1 : 2]}</BreadcrumbPage></BreadcrumbItem></>}
      </BreadcrumbList></Breadcrumb>
      {role && <PageSearch locale={locale} pages={pages} />}
      {!isMobile && account}
    </header>
  </>;
}
