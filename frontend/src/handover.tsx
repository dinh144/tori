import { useState, type ComponentProps, type ReactNode } from "react";
import { Link, useParams } from "react-router";
import { formatPrice, type BikeMedia, type Locale } from "./api";
import { useCart } from "./cart";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { Viewer } from "./media";
import { request, useAdminData } from "./staff-request";
import { Loading, Nothing, WaitButton } from "./states";
import { optionText } from "./variant-choices";
import { day } from "./warranty";
import "./handover.css";

type Fit = "fits" | "fits_by_specification" | "unknown" | "does_not_fit";
type Point = {
  id: number; vi: string; en: string; dimension: string | null; interface: string;
  position: number[] | null;
  options: { sku: string; available: boolean; previews: { store: string; total_minor: number; currency: "VND" | "USD"; transfer: number[] | null }[]; result: Fit; reason: string;
    // Only on handover screens: the published-spec verdict, kept apart from the inspection verdict.
    specification?: Exclude<Fit, "fits"> }[];
  services: { code: string; vi: string; en: string }[];
};

export const actions = {
  inspection: { vi: "Kiểm tra xe", en: "Inspection" },
  installed: { vi: "Đã lắp", en: "Installed" },
  loose: { vi: "Giao rời", en: "Supplied loose" },
  service: { vi: "Dịch vụ đã làm", en: "Completed service" },
  replacement: { vi: "Thay thế", en: "Replacement" },
};

type Visit = { id: string; starts_at: string; store_vi: string; store_en: string; name_vi: string; name_en: string; accepted_quote_vnd: number | null };

type Card = {
  bike_unit_id: string; order_id: string; name: string; sku: string; size: string; finish: string;
  lot: string; serial?: string | null; revision: number | null; ordinal: number; received_at: string; active: boolean; media: BikeMedia | null;
  events: { id: number; kind: keyof typeof actions; position: string | null; sku: string; service?: string; lot: string; recorded_at: string }[];
  returns: { status: string; requested_at: string; unit_id: string }[];
  notices: { reason: string; withdrawn_at: string }[];
  // Only in the customer's own list.
  visits?: Visit[];
};

/** A repair says what was agreed, never what was paid: the shop does not record that money. */
function Visits({ visits, labelledBy, locale }: { visits: Visit[]; labelledBy: string; locale: Locale }) {
  const vi = locale === "vi";
  return <ul className="account-orders" aria-labelledby={labelledBy}>{visits.map((visit) => <li key={visit.id}>
    <small>{day(visit.starts_at, locale)}</small><br />
    <Link to={"/workshop/bookings/" + visit.id}>{visit[`name_${locale}`]}</Link> · {visit[`store_${locale}`]}
    {visit.accepted_quote_vnd !== null && ` · ${vi ? "Báo giá đã đồng ý" : "Accepted quote"}: ${formatPrice(visit.accepted_quote_vnd, locale, "VND")}`}
  </li>)}</ul>;
}

function AddItem({ bike, locale, sku }: { bike: string; locale: Locale; sku?: string }) {
  const { invalidate } = useCart();
  const vi = locale === "vi";
  const [state, setState] = useState<"idle" | "busy" | "error" | "added">("idle");
  return <form className="bike-item" onSubmit={async event => {
    event.preventDefault();
    const item = sku ?? String(new FormData(event.currentTarget).get("sku")).trim();
    setState("busy");
    try {
      const { checkout_id, revision } = await request<{ checkout_id: string; revision: number }>("/cart");
      await request("/me/bikes/" + bike + "/items", {
        method: "POST", body: JSON.stringify({ sku: item, checkout_id, revision, loose: true }),
      });
      invalidate();
      setState("added");
    } catch { setState("error"); }
  }}>
    {!sku && <label>{vi ? "Mã sản phẩm mới" : "New item SKU"}
      <Input name="sku" required maxLength={128} onChange={() => setState("idle")} disabled={state === "busy"} />
    </label>}
    <WaitButton type="submit" busy={state === "busy"} disabled={state === "added"}>{vi ? "Thêm vào giỏ, giao rời" : "Add loose to cart"}</WaitButton>
    {state === "added" && <p role="status" className="notice" data-tone="success">{vi ? "Đã thêm sản phẩm. Không tính lại tiền xe." : "Item added. The bike won’t be charged again."}</p>}
    {state === "error" && <p role="alert">{vi ? "Không thể thêm. Hãy kiểm tra mã, giỏ hàng và trạng thái xe." : "Could not add this item. Check the SKU, cart and bike status."}</p>}
  </form>;
}

export function PartViewer({ path, bike, stage = (photos) => photos(), ...viewer }: ComponentProps<typeof Viewer> & {
  path: string | null; bike?: string; stage?: (photos: (stand?: ComponentProps<typeof Viewer>["stand"]) => ReactNode) => ReactNode;
}) {
  const { locale } = viewer;
  const vi = locale === "vi";
  const { data } = useAdminData<Point[]>(path ? path + (path.includes("?") ? "&" : "?") + "locale=" + locale : null);
  const [selected, select] = useState<number>();
  const point = data?.find(p => p.id === selected);
  const results = vi ? { fits: "Vừa", fits_by_specification: "Hợp theo thông số, cần kiểm tra tại cửa hàng", unknown: "Cần kiểm tra", does_not_fit: "Không vừa" }
    : { fits: "Fits", fits_by_specification: "Matches the specifications, check at the store", unknown: "Check required", does_not_fit: "Does not fit" };
  const specified = vi ? { fits_by_specification: "Theo thông số: hợp", unknown: "Theo thông số: chưa rõ", does_not_fit: "Theo thông số: không hợp" }
    : { fits_by_specification: "By specification: fits", unknown: "By specification: unknown", does_not_fit: "By specification: does not fit" };
  return <div className="bike-parts">
    {stage((stand) => <Viewer key={viewer.media?.id ?? viewer.media?.poster_path} {...viewer} stand={stand}>{data?.map(p => p.position && <Button key={p.id}
      data-position={p.position.join(" ")} aria-pressed={selected === p.id}
      onClick={() => select(p.id)}>{p[locale]}</Button>)}</Viewer>)}
    {!!data?.length && <section>
      <h3>{vi ? "Phụ tùng và dịch vụ" : "Parts and service"}</h3>
      <div className="toolbar">{data.map(p => <Button key={p.id} variant="outline" aria-pressed={selected === p.id}
        onClick={() => select(p.id)}>{p[locale]}</Button>)}</div>
      {point && <div aria-live="polite">
        <p>{point.dimension ?? (point.interface === "valve"
          ? vi ? "Kiểm tra loại van và chiều dài thân van." : "Check the valve type and stem length."
          : vi ? "Nhờ xưởng kiểm tra kích thước chỗ lắp." : "Ask the workshop to measure the mounting interface.")}</p>
        {point.options.map(item => <div key={item.sku}>
          <strong>{item.sku}</strong>{!(item.specification && item.reason === "inspection_required") && <> · {results[item.result]}</>}
          {item.specification && <p>{specified[item.specification]}</p>}
          {item.previews.map(p => <p key={p.store}>{p.store} · {formatPrice(p.total_minor, locale, p.currency)}
            {p.transfer && (vi ? " · Chuyển kho " : " · Transfer ") + p.transfer.join("–") + (vi ? " ngày" : " days")}</p>)}
          {!item.available ? <p>{vi ? "Chưa thể mua" : "Unavailable"}</p> : bike && <AddItem bike={bike} sku={item.sku} locale={locale} />}
        </div>)}
        {point.services.map(service => <p key={service.code}><Link to={"/workshop?service=" + encodeURIComponent(service.code)}>{service[locale]}</Link></p>)}
      </div>}
      <Link to="/workshop">{vi ? "Kiểm tra tại xưởng" : "Workshop inspection"}</Link>
    </section>}
  </div>;
}

export function Bikes({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const { orderId } = useParams();
  const { data, error, status } = useAdminData<Card[]>(orderId ? "/orders/" + encodeURIComponent(orderId) + "/handover" : "/me/bikes");
  const { data: repairs, error: repairsFailed } = useAdminData<Visit[]>(!orderId && data ? "/me/repairs" : null);
  const date = (value: string) => day(value, locale);
  const states: Record<string, string> = { requested: "Đã yêu cầu", approved: "Đã duyệt", received: "Đã nhận lại", completed: "Hoàn tất", rejected: "Đã từ chối", withdrawn: "Đã rút", exchanged: "Đã đổi" };
  return <section className="bike-book">
    <Link to="/account">← {vi ? "Tài khoản" : "Account"}</Link>
    <h1>{orderId ? vi ? "Phiếu bàn giao" : "Handover Card" : vi ? "Xe của tôi" : "My bikes"}</h1>
    {status === 401 ? <p className="notice" data-tone="info"><Link to="/account/login">{vi ? "Đăng nhập để xem xe của bạn" : "Sign in to view your bikes"}</Link></p>
      : error ? <p role="alert">{vi ? "Không tải được danh sách xe. Hãy tải lại trang." : "Could not load your bikes. Reload the page."}</p>
      : !data ? <Loading locale={locale} rows={2} />
      : !data.length && <Nothing next={<Link to="/account">{vi ? "Xem đơn hàng của bạn" : "View your orders"}</Link>}>{vi ? "Chưa có xe đã nhận." : "No bikes received yet."}</Nothing>}
    {data?.map(card => {
      const active = card.active && !card.returns.some(r => r.unit_id === card.bike_unit_id && !["rejected", "withdrawn"].includes(r.status));
      return <article className="detail" key={card.bike_unit_id}>
        <PartViewer media={card.media ?? undefined} name={card.name} locale={locale} bike={active ? card.bike_unit_id : undefined}
          path={active ? "/me/bikes/" + card.bike_unit_id + "/parts" : null} />
        <div className="buy-panel">
          <div className="eyebrow">{vi ? "Đã nhận" : "Received"} · {date(card.received_at)}</div>
          <h2>{card.name}</h2>
          <p>{[card.sku, `#${card.ordinal}`, optionText({ size: card.size, finish: card.finish }, locale)].filter(Boolean).join(" · ")}</p>
          {card.lot && card.lot !== "unverified" && <p>{card.revision != null && `${vi ? "Phiên bản" : "Revision"} ${card.revision} · `}{vi ? "Lô" : "Lot"} {card.lot}</p>}
          <p>{vi ? "Số khung" : "Frame serial"}: {card.serial ?? (vi ? "chưa ghi nhận" : "not recorded")}</p>
          <h3>{vi ? "Lịch sử bàn giao" : "Handover history"}</h3>
          {!card.events.some(e => e.kind === "installed" || e.kind === "loose") && <p>{vi ? "Chưa có xác nhận lắp đặt." : "Installation unconfirmed."}</p>}
          {card.events.map(e => <p key={e.id}><small>{date(e.recorded_at)}</small><br />
            <strong>{actions[e.kind][locale]}</strong> · {[e.service ?? e.sku, e.position, e.lot !== "unverified" && e.lot].filter(Boolean).join(" · ")}</p>)}
          {card.returns.map((r, i) => <p key={i}>{date(r.requested_at)} · {vi ? "Trả hàng" : "Return"} · {vi ? states[r.status] : r.status}</p>)}
          {card.notices.map((n, i) => <p key={i}>{date(n.withdrawn_at)} · {vi ? "Thu hồi xác nhận độ vừa" : "Fit withdrawn"} · {n.reason}</p>)}
          {card.visits && <>
            <h3 id={"visits-" + card.bike_unit_id}>{vi ? "Lịch sử bảo dưỡng" : "Service history"}</h3>
            {card.visits.length ? <Visits visits={card.visits} labelledBy={"visits-" + card.bike_unit_id} locale={locale} />
              : <p>{vi ? "Chưa ghi nhận lần bảo dưỡng nào cho xe này." : "No workshop visits recorded for this bike."}</p>}
          </>}
          {active && <AddItem bike={card.bike_unit_id} locale={locale} />}
          <Link to={"/orders/" + card.order_id}>{vi ? "Bảo hành và yêu cầu bảo hành" : "Warranty and warranty requests"}</Link>
          {!orderId && <> · <Link to={"/orders/" + card.order_id + "/handover"}>{vi ? "Phiếu bàn giao" : "Handover Card"}</Link></>}
        </div>
      </article>;
    })}
    {repairsFailed && <p role="alert">{vi ? "Không tải được các lần sửa xe. Hãy tải lại trang." : "Could not load your repair visits. Reload the page."}</p>}
    {!!repairs?.length && <section aria-labelledby="repairs-title">
      <h2 id="repairs-title">{vi ? "Các lần sửa xe" : "Repair visits"}</h2>
      <p>{vi ? "Lịch sửa xe chưa ghi là xe nào, nên các lần này đứng riêng." : "A repair booking does not record which bike it was for, so these visits stand apart."}</p>
      <Visits visits={repairs} labelledBy="repairs-title" locale={locale} />
    </section>}
    <Link to="/account/claim">{vi ? "Thêm đơn hàng vào tài khoản" : "Claim a guest order"}</Link>
  </section>;
}
