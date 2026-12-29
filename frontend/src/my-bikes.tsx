import { Link, useParams } from "react-router";
import type { BikeMedia, Locale } from "./api";
import { PartViewer } from "./handover";
import { actions } from "./handover-actions";
import { extraPart } from "./lazy-page";
import { NextService, type NextServiceDue } from "./next-service";
import { useAdminData } from "./staff-request";
import { Loading, Nothing } from "./states";
import { optionText } from "./variant-choices";
import "./my-bikes.css";

const AddItem = extraPart(async () => (await import("./my-bike-item")).AddItem);

type Card = {
  bike_unit_id: string; order_id: string; name: string; sku: string; size: string; finish: string;
  lot: string; serial?: string | null; revision: number | null; ordinal: number; received_at: string; active: boolean; media: BikeMedia | null;
  events: { id: number; kind: keyof typeof actions; position: string | null; sku: string; service?: string; lot: string; recorded_at: string }[];
  returns: { status: string; requested_at: string; unit_id: string }[];
  notices: { reason: string; withdrawn_at: string }[];
};

export function Bikes({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const { orderId } = useParams();
  const { data, error, status } = useAdminData<Card[]>(orderId ? "/orders/" + encodeURIComponent(orderId) + "/handover" : "/me/bikes");
  const service = useAdminData<NextServiceDue[]>(orderId ? null : "/me/bikes/next-service");
  const date = (value: string) => new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeZone: "Asia/Ho_Chi_Minh" }).format(new Date(value));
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
      const due = active ? service.data?.find(row => row.bike_unit_id === card.bike_unit_id) : undefined;
      return <article className="detail" key={card.bike_unit_id}>
        <PartViewer media={card.media ?? undefined} name={card.name} locale={locale}
          addItem={active ? (sku) => <AddItem bike={card.bike_unit_id} sku={sku} locale={locale} /> : undefined}
          path={active ? "/me/bikes/" + card.bike_unit_id + "/parts" : null} />
        <div className="buy-panel">
          <div className="eyebrow">{vi ? "Đã nhận" : "Received"} · {date(card.received_at)}</div>
          <h2>{card.name}</h2>
          <p>{[card.sku, `#${card.ordinal}`, optionText({ size: card.size, finish: card.finish }, locale)].filter(Boolean).join(" · ")}</p>
          {card.lot && card.lot !== "unverified" && <p>{card.revision != null && `${vi ? "Phiên bản" : "Revision"} ${card.revision} · `}{vi ? "Lô" : "Lot"} {card.lot}</p>}
          <p>{vi ? "Số khung" : "Frame serial"}: {card.serial ?? (vi ? "chưa ghi nhận" : "not recorded")}</p>
          {due && <NextService due={due} locale={locale} />}
          {active && service.error && <p role="alert">{vi ? "Không tải được ngày bảo dưỡng tới." : "Could not load the next service date."}</p>}
          <h3>{vi ? "Lịch sử bàn giao" : "Handover history"}</h3>
          {!card.events.some(e => e.kind === "installed" || e.kind === "loose") && <p>{vi ? "Chưa có xác nhận lắp đặt." : "Installation unconfirmed."}</p>}
          {card.events.map(e => <p key={e.id}><small>{date(e.recorded_at)}</small><br />
            <strong>{actions[e.kind][locale]}</strong> · {[e.service ?? e.sku, e.position, e.lot !== "unverified" && e.lot].filter(Boolean).join(" · ")}</p>)}
          {card.returns.map((r, i) => <p key={i}>{date(r.requested_at)} · {vi ? "Trả hàng" : "Return"} · {vi ? states[r.status] : r.status}</p>)}
          {card.notices.map((n, i) => <p key={i}>{date(n.withdrawn_at)} · {vi ? "Thu hồi xác nhận độ vừa" : "Fit withdrawn"} · {n.reason}</p>)}
          {active && <AddItem bike={card.bike_unit_id} locale={locale} />}
          <Link to={"/orders/" + card.order_id}>{vi ? "Bảo hành và yêu cầu bảo hành" : "Warranty and warranty requests"}</Link>
          {!orderId && <> · <Link to={"/orders/" + card.order_id + "/handover"}>{vi ? "Phiếu bàn giao" : "Handover Card"}</Link></>}
        </div>
      </article>;
    })}
    <Link to="/account/claim">{vi ? "Thêm đơn hàng vào tài khoản" : "Claim a guest order"}</Link>
  </section>;
}
