import { useState } from "react";
import { Link, useParams } from "react-router";
import type { BikeMedia, Locale } from "./api";
import { Button } from "./components/ui/button";
import { PartViewer } from "./handover";
import { actions } from "./handover-actions";
import { extraPart } from "./lazy-page";
import { NextService, type NextServiceDue } from "./next-service";
import { useAdminData } from "./staff-request";
import { ErrorState, Loading, Nothing, PageHeader } from "./states";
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

const returnStates: Record<string, Record<Locale, string>> = {
  requested: { vi: "Đã yêu cầu", en: "Requested" },
  approved: { vi: "Đã duyệt", en: "Approved" },
  received: { vi: "Đã nhận lại", en: "Received" },
  completed: { vi: "Hoàn tất", en: "Completed" },
  rejected: { vi: "Đã từ chối", en: "Rejected" },
  withdrawn: { vi: "Đã rút", en: "Withdrawn" },
  exchanged: { vi: "Đã đổi", en: "Exchanged" },
};

const recordDate = (value: string, locale: Locale) =>
  new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeZone: "Asia/Ho_Chi_Minh" }).format(new Date(value));

function BikeHistory({ card, locale }: { card: Card; locale: Locale }) {
  const vi = locale === "vi";
  return <>
    <h3>{vi ? "Lắp đặt" : "Installation"}</h3>
    {!card.events.some((event) => event.kind === "installed") &&
      <p>{vi ? "Chưa có xác nhận lắp đặt." : "Installation unconfirmed."}</p>}
    <ul className="handover-events">
      {card.events.map((event) => <li key={event.id}><time dateTime={event.recorded_at}>{recordDate(event.recorded_at, locale)}</time>
        <p><strong>{actions[event.kind][locale]}</strong> · {[event.service ?? event.sku, event.position, event.lot !== "unverified" && event.lot].filter(Boolean).join(" · ")}</p></li>)}
      {card.returns.map((row, index) => <li key={index}><time dateTime={row.requested_at}>{recordDate(row.requested_at, locale)}</time>
        <p><strong>{vi ? "Trả hàng" : "Return"}</strong> · {returnStates[row.status]?.[locale] ?? row.status}</p></li>)}
      {card.notices.map((row, index) => <li key={index}><time dateTime={row.withdrawn_at}>{recordDate(row.withdrawn_at, locale)}</time>
        <p><strong>{vi ? "Thu hồi xác nhận độ vừa" : "Fit withdrawn"}</strong> · {row.reason}</p></li>)}
    </ul>
  </>;
}

function HandoverRecord({ locale, orderId }: { locale: Locale; orderId: string }) {
  const vi = locale === "vi";
  const [retry, setRetry] = useState(0);
  const path = "/orders/" + encodeURIComponent(orderId);
  const { data, error, status } = useAdminData<Card[]>(path + "/handover" + (retry ? "?v=" + retry : ""));
  const viewOrder = vi ? "Xem đơn hàng" : "View order";
  return <section className="handover-record">
    <Link className="handover-back" to={path}>← {vi ? "Đơn hàng" : "Order"}</Link>
    <PageHeader title={vi ? "Phiếu bàn giao" : "Handover Card"} />
    {status === 401 || status === 403 || status === 404
      ? <ErrorState title={vi ? "Bạn không có quyền xem phiếu này." : "You cannot view this record."}
        action={<Button variant="outline" render={<Link to={status === 401 ? "/account/login" : path} />}>{status === 401 ? vi ? "Đăng nhập" : "Sign in" : viewOrder}</Button>} />
      : error ? <ErrorState title={vi ? "Không tải được phiếu bàn giao." : "Could not load the handover record."}
        action={<Button variant="outline" onClick={() => setRetry((value) => value + 1)}>{vi ? "Thử lại" : "Try again"}</Button>} />
      : !data ? <Loading locale={locale} rows={2} />
      : !data.length ? <Nothing next={<Button render={<Link to={path} />}>{viewOrder}</Button>}>{vi ? "Chưa có xe đã bàn giao." : "No bikes handed over yet."}</Nothing>
      : data.map((card) => {
        const active = card.active && !card.returns.some((row) => row.unit_id === card.bike_unit_id && !["rejected", "withdrawn"].includes(row.status));
        return <article key={card.bike_unit_id}>
          <header className="handover-identity">
            <p>{vi ? "Đã nhận" : "Received"} · <time dateTime={card.received_at}>{recordDate(card.received_at, locale)}</time></p>
            <h2>{card.name}</h2>
            <p>{vi ? "Số khung" : "Frame serial"}: <strong>{card.serial ?? (vi ? "chưa ghi nhận" : "not recorded")}</strong></p>
          </header>
          <div className="handover-photo">
            <PartViewer media={card.media ?? undefined} name={card.name} locale={locale}
              addItem={active ? (sku) => <AddItem bike={card.bike_unit_id} sku={sku} locale={locale} /> : undefined}
              path={active ? "/me/bikes/" + card.bike_unit_id + "/parts" : null} />
          </div>
          <div className="handover-facts">
            <p>{[card.sku, `#${card.ordinal}`, optionText({ size: card.size, finish: card.finish }, locale)].filter(Boolean).join(" · ")}</p>
            {card.lot && card.lot !== "unverified" && <p>{card.revision != null && `${vi ? "Phiên bản" : "Revision"} ${card.revision} · `}{vi ? "Lô" : "Lot"} {card.lot}</p>}
            <BikeHistory card={card} locale={locale} />
            {active && <AddItem bike={card.bike_unit_id} locale={locale} />}
            <Button render={<Link to={path} />}>{viewOrder}</Button>
            <Link to={path}>{vi ? "Bảo hành và yêu cầu bảo hành" : "Warranty and warranty requests"}</Link>
          </div>
        </article>;
      })}
  </section>;
}

export function Bikes({ locale }: { locale: Locale }) {
  const { orderId } = useParams();
  return orderId ? <HandoverRecord key={orderId} orderId={orderId} locale={locale} /> : <BikeBook locale={locale} />;
}

function BikeBook({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const [retry, setRetry] = useState(0);
  const { data, error, status } = useAdminData<Card[]>("/me/bikes" + (retry ? "?v=" + retry : ""));
  const service = useAdminData<NextServiceDue[]>("/me/bikes/next-service");
  const customerLink = <Link to="/account/claim">{vi ? "Thêm đơn hàng vào tài khoản" : "Claim a guest order"}</Link>;
  if (status === 401) return <section className="bike-book bike-book-guest">
    <PageHeader title={vi ? "Xe của tôi" : "My bikes"} description={vi ? "Đăng nhập để xem xe và bảo hành." : "Sign in to see your bikes and warranty."} />
    <Button render={<Link to="/account/login" state={{ next: "/me/bikes" }} />}>{vi ? "Đăng nhập" : "Sign in"}</Button>
  </section>;
  return <section className="bike-book">
    <Link className="handover-back" to="/account">← {vi ? "Tài khoản" : "Account"}</Link>
    <PageHeader title={vi ? "Xe của tôi" : "My bikes"} />
    {error ? <ErrorState title={vi ? "Không tải được danh sách xe." : "Could not load bikes."}
        action={<Button variant="outline" onClick={() => setRetry((value) => value + 1)}>{vi ? "Thử lại" : "Try again"}</Button>} />
      : !data ? <Loading locale={locale} rows={2} />
      : !data.length && <Nothing next={<Button render={<Link to="/account" />}>{vi ? "Xem đơn hàng của bạn" : "View your orders"}</Button>}>{vi ? "Chưa có xe đã nhận." : "No bikes received yet."}</Nothing>}
    {data?.map((card) => {
      const pending = card.returns.filter((row) => row.unit_id === card.bike_unit_id && !["rejected", "withdrawn"].includes(row.status));
      const active = card.active && !pending.length;
      const due = active ? service.data?.find((row) => row.bike_unit_id === card.bike_unit_id) : undefined;
      const orderPath = "/orders/" + card.order_id;
      return <article className="bike-record" key={card.bike_unit_id}>
        <header><h2>{card.name}</h2></header>
        <div className="bike-record-photo">
          <PartViewer media={card.media ?? undefined} name={card.name} locale={locale}
            addItem={active ? (sku) => <AddItem bike={card.bike_unit_id} sku={sku} locale={locale} /> : undefined}
            path={active ? "/me/bikes/" + card.bike_unit_id + "/parts" : null} />
        </div>
        <div className="bike-record-facts">
          <p>{vi ? "Số khung" : "Frame serial"}: <strong>{card.serial ?? (vi ? "chưa ghi nhận" : "not recorded")}</strong></p>
          <p>{vi ? "Đã nhận" : "Received"} · <time dateTime={card.received_at}>{recordDate(card.received_at, locale)}</time></p>
          {pending.map((row, index) => <p className="bike-return-state" key={index}>
            <strong>{vi ? "Trả hàng" : "Return"}</strong> · {returnStates[row.status]?.[locale] ?? row.status}
          </p>)}
          <p>{[card.sku, `#${card.ordinal}`, optionText({ size: card.size, finish: card.finish }, locale)].filter(Boolean).join(" · ")}</p>
          {card.lot && card.lot !== "unverified" && <p>{card.revision != null && `${vi ? "Phiên bản" : "Revision"} ${card.revision} · `}{vi ? "Lô" : "Lot"} {card.lot}</p>}
          {due && <NextService due={due} locale={locale} />}
          {active && service.error && <p role="alert">{vi ? "Không tải được ngày bảo dưỡng tới." : "Could not load the next service date."}</p>}
          <div className="bike-record-links">
            <Button render={<Link to={orderPath} />}>{vi ? "Bảo hành và yêu cầu bảo hành" : "Warranty and warranty requests"}</Button>
            <Link to={orderPath + "/handover"}>{vi ? "Phiếu bàn giao" : "Handover Card"}</Link>
          </div>
          {active && <AddItem bike={card.bike_unit_id} locale={locale} />}
        </div>
      </article>;
    })}
    {data && <div className="bike-record-links">{customerLink}</div>}
  </section>;
}
