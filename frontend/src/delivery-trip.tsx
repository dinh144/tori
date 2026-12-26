import { Component, lazy, Suspense, useCallback, useEffect, useReducer, useRef, useState, useSyncExternalStore, type ReactNode } from "react";
import { shopRequest, type Locale } from "./api";
import { Button } from "./components/ui/button";
import { Courier } from "./courier";
import type { Point, Road } from "./trip-road";
import "./trip.css";

const TripMap = lazy(() => import("./trip-map"));

export type Trip = {
  id: string; attempt: number; pace: "demo" | "real"; state: "moving" | "paused" | "arrived" | "failed" | "delivered" | "returning";
  step: "left" | "on_way" | "near" | "arrived"; steps: { step: Trip["step"]; at: string | null }[];
  fraction: number; rate: number; remaining_seconds: number; position: Point | null; speed: number; failed_at: string | null; failed_reason: string | null; revision: number;
};
export type Delivery = { shipment_id: string; store_id: number; status: string; promised_on: string; delivered_at: string | null; place: string | null; trip: Trip };
type Answer = { server_time: string; deliveries: Delivery[] };
/** `at` is this browser's own clock, so a wrong wall clock never moves the parcel. */
export type Seen = Answer & { at: number };

const copy = {
  vi: {
    label: "Giao hàng mô phỏng", honest: "Đây là mô phỏng cho bài học. Không có hãng vận chuyển nào và không có hàng thật trên đường.",
    left: "Vừa rời cửa hàng", on_way: "Đang tới", near: "Sắp đến nơi", paused: "Đang tạm dừng", arrived: "Đã tới nơi", waiting: "Nhân viên xác nhận sau khi bạn nhận hàng.", confirm: "Hãy xác nhận sau khi khách nhận hàng.",
    pay: (amount: string) => `Trả ${amount} tiền mặt khi nhận hàng.`, collect: (amount: string) => `Cần thu ${amount} tiền mặt.`, record: "Ghi nhận ở phần Tiền mặt",
    failed: "Lần giao này chưa thành công", still: "còn khoảng", expected: "Dự kiến tới lúc", to: "đến", reason: "Lý do", attempt: "Lần giao thứ",
    steps: { left: "Đã rời cửa hàng", on_way: "Đang giao", near: "Sắp đến nơi", delivered: "Đã giao" }, done: "đã xong",
    tilt: "Xem 3D", flat: "Xem từ trên xuống", drawn: "Xem đường vẽ", map: "Xem bản đồ", stop: "Dừng chuyển động", go: "Cho chuyển động", loading: "Đang mở bản đồ…",
    about: (place: string) => `Điểm đến trên bản đồ là khoảng giữa ${place}, không phải địa chỉ của bạn. Vị trí cửa hàng cũng chỉ là ước chừng.`,
    aboutDesk: (place: string) => `Điểm đến trên bản đồ là khoảng giữa ${place}, không phải địa chỉ của khách. Vị trí cửa hàng cũng chỉ là ước chừng.`, far: "Bản đồ chỉ có cho nội thành Hà Nội và TP. Hồ Chí Minh, nên đây là đường vẽ minh họa.", broken: "Không mở được bản đồ, nên đây là đường vẽ minh họa. Các bước bên dưới vẫn đúng.",
    store: "Cửa hàng Tori", target: (place: string | null) => place ? `Khoảng ${place}` : "Nơi nhận", picture: "Hình vẽ chim Tori trên đường giao hàng mô phỏng", late: "Mất kết nối. Đang thử lại.", unknown: "Chưa tải được trạng thái giao hàng mô phỏng. Đang thử lại.",
  },
  en: {
    label: "Simulated delivery", honest: "This is a simulation for a course. There is no carrier and no real parcel on the road.",
    left: "Just left the store", on_way: "On its way", near: "Almost there", paused: "Paused", arrived: "At the destination", waiting: "Staff confirm once you have received it.", confirm: "Confirm once the customer has received it.",
    pay: (amount: string) => `Pay ${amount} in cash when you receive the parcel.`, collect: (amount: string) => `Collect ${amount} in cash.`, record: "Record it under Cash",
    failed: "This attempt did not succeed", still: "about", expected: "Expected at", to: "to", reason: "Reason", attempt: "Attempt",
    steps: { left: "Left the store", on_way: "On its way", near: "Almost there", delivered: "Delivered" }, done: "done",
    tilt: "View in 3D", flat: "View from above", drawn: "View drawn road", map: "View map", stop: "Stop motion", go: "Allow motion", loading: "Opening the map…",
    about: (place: string) => `The destination on the map is roughly the middle of ${place}, not your address. The store's position is approximate too.`,
    aboutDesk: (place: string) => `The destination on the map is roughly the middle of ${place}, not the customer's address. The store's position is approximate too.`, far: "The map covers only the inner areas of Hanoi and Ho Chi Minh City, so this is a drawing.", broken: "The map could not open, so this is a drawing. The steps below are still correct.",
    store: "Tori store", target: (place: string | null) => place ? `Around ${place}` : "Destination", picture: "Drawing of the Tori bird on the simulated delivery road", late: "Connection lost. Trying again.", unknown: "Could not load the state of the simulated delivery. Trying again.",
  },
};
// Where the marker stands when it does not move: at the start of its step.
const stepShare = { left: 0, on_way: .08, near: .85, arrived: 1 };

const calm = matchMedia("(prefers-reduced-motion: reduce)");
const onCalm = (tell: () => void) => { calm.addEventListener("change", tell); return () => calm.removeEventListener("change", tell); };
export const onTheme = (tell: () => void) => {
  const watch = new MutationObserver(tell);
  watch.observe(document.documentElement, { attributeFilter: ["data-theme"] });
  return () => watch.disconnect();
};

/**
 * Asks where the parcels are: once, and then every 15 seconds while one is under way and the page is in view.
 * After a missed visit every minute: a parcel still sent can get another attempt.
 * No path, no question; a new version asks again.
 */
export function useTrips(path: string | undefined, version: number) {
  const [seen, setSeen] = useState<Seen>();
  const [late, setLate] = useState(false);
  useEffect(() => {
    if (!path) return;
    let timer = 0, ended = false;
    const ask = async () => {
      window.clearTimeout(timer);
      if (document.hidden) return;
      let pause = 15_000;
      try {
        const answer = await shopRequest<Answer>(`${path}/trips`);
        if (ended) return;
        setSeen({ ...answer, at: performance.now() });
        setLate(false);
        const sent = answer.deliveries.filter(({ status }) => status === "shipped");
        if (!sent.length) return;
        if (sent.every(({ trip }) => trip.failed_at)) pause = 60_000;
      } catch {
        if (ended) return;
        setLate(true);
      }
      window.clearTimeout(timer);
      timer = window.setTimeout(ask, pause);
    };
    const wake = () => { if (!document.hidden) void ask(); };
    void ask();
    document.addEventListener("visibilitychange", wake);
    return () => { ended = true; window.clearTimeout(timer); document.removeEventListener("visibilitychange", wake); };
  }, [path, version]);
  return { seen, late };
}

/** An order asks about its rides only once a parcel has left. */
export const hasLeft = ({ status }: { status: string }) => ["shipped", "delivered", "returning", "returned"].includes(status);

export class MapBoundary extends Component<{ onFail: () => void; children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  componentDidCatch() { this.props.onFail(); }
  render() { return this.state.failed ? null : this.props.children; }
}

function left(seconds: number, locale: Locale) {
  const unit = seconds < 90 ? "second" : "minute";
  return new Intl.NumberFormat(locale === "vi" ? "vi-VN" : "en-US", { style: "unit", unit, unitDisplay: "long" }).format(unit === "second" ? Math.max(10, Math.ceil(seconds / 10) * 10) : Math.ceil(seconds / 60));
}

function DrawnRoad({ share, moving, label, store, target }: { share: number; moving: boolean; label: string; store: string; target: string }) {
  // Two curves of the same width; a point of each is plain arithmetic, so no path has to be measured.
  const at = 60 + share * 480, half = at < 300 ? 0 : 1, t = at / 300 - half;
  const [a, b, c] = half ? [320, 390, 290] : [330, 250, 320];
  const y = (1 - t) ** 2 * a + 2 * t * (1 - t) * b + t * t * c;
  return <div className="trip-drawn" role="img" aria-label={label}>
    <svg viewBox="0 110 600 280" aria-hidden="true">
      <g className="trip-houses"><path d="M60 270h50v-90h-50zM118 262h34v-130h-34zM430 290h44V170h-44zM482 286h60V210h-60z" /></g>
      <g className="trip-trees"><circle cx="232" cy="255" r="24" /><circle cx="392" cy="272" r="18" /></g>
      <path className="trip-ground" d="M0 330Q150 250 300 320T600 290V600H0Z" /><path className="trip-lane" d="M0 352Q150 272 300 342T600 312" />
      <g className="trip-bird" data-moving={moving || undefined} style={{ transform: `translate(${at - 48}px, ${y - 72}px)` }}><svg width="96" height="96"><Courier /></svg></g>
    </svg>
    <div className="trip-ends"><span>{store}</span><span>{target}</span></div>
  </div>;
}

/** One ride. The page around it says the state of the parcel, and TripNotes what holds for all rides. `cash` is the amount still to pay at the door. */
export function TripCard({ locale, path, row, seen, name, desk, cash }: { locale: Locale; path: string; row: Delivery; seen: Seen; name?: string; desk?: boolean; cash?: string }) {
  const text = copy[locale];
  const { trip } = row;
  const still = useSyncExternalStore(onCalm, () => calm.matches);
  const theme = useSyncExternalStore(onTheme, () => document.documentElement.dataset.theme);
  const [motionChoice, setMotion] = useState<boolean>();
  const [mapOpen, setMapOpen] = useState(false);
  const [tilted, setTilted] = useState(false);
  const [broken, setBroken] = useState(false);
  const [road, setRoad] = useState<Road>();
  const [, tick] = useReducer((count: number) => count + 1, 0);
  const motion = motionChoice ?? !still;
  // The map is large, so it loads only when somebody asks for it.
  const map = mapOpen && !broken && !!trip.position;
  useEffect(() => {
    if (!map) return;
    let active = true;
    void shopRequest<Road>(`${path}/trips/${trip.id}/road`).then((found) => { if (active) setRoad(found); }, () => { if (active) setBroken(true); });
    return () => { active = false; };
  }, [path, trip.id, map]);
  // Between two answers the page counts on by itself.
  const riding = trip.state === "moving";
  useEffect(() => {
    if (!riding) return;
    const timer = window.setInterval(tick, 1000);
    return () => window.clearInterval(timer);
  }, [riding]);
  const fail = useCallback(() => setBroken(true), []);

  const latest = useRef({ trip, at: seen.at, motion });
  latest.current = { trip, at: seen.at, motion };
  const share = useCallback(() => {
    const { trip: now, at, motion: moves } = latest.current;
    if (!moves) return now.state === "delivered" ? 1 : stepShare[now.step];
    return Math.min(1, now.fraction + now.rate * (performance.now() - at) / 1000);
  }, []);

  if (trip.state === "returning") return <section className="trip" aria-label={name ?? text.label}>
    <div className="trip-text"><span className="trip-label">{text.label}</span>{trip.failed_reason && <p>{text.reason}: {trip.failed_reason}</p>}</div>
  </section>;

  const clock = (value: string | number) => new Intl.DateTimeFormat(locale === "vi" ? "vi-VN" : "en-US", { hour: "2-digit", minute: "2-digit", timeZone: "Asia/Ho_Chi_Minh" }).format(new Date(value));
  const target = text.target(row.place);
  const headline = trip.state === "delivered" ? undefined : riding ? text[trip.step] : text[trip.state as "paused" | "arrived" | "failed"];
  const arrives = riding ? Date.parse(seen.server_time) + trip.remaining_seconds * 1000 : undefined;
  const times: Record<string, string | null | undefined> = { ...Object.fromEntries(trip.steps.map(({ step, at }) => [step, at])), delivered: row.delivered_at };
  const steps = Object.entries(text.steps);
  // At the door the ride is over and nothing is delivered yet: between two steps, so none is the current one.
  const current = trip.state === "delivered" ? steps.length - 1 : { left: 0, on_way: 1, near: 2, arrived: 2.5 }[trip.step];
  const moving = motion && !!trip.rate;

  return <section className="trip" aria-label={name ?? text.label}>
    <div className="trip-view" data-map={map || undefined}>
      {map ? <MapBoundary onFail={fail}><Suspense fallback={<p role="status">{text.loading}</p>}>
        {road ? <TripMap key={`${trip.id}:${locale}:${theme}`} locale={locale} road={road} share={share} stand={moving ? undefined : share()} tilted={tilted} store={text.store} target={target} onFail={fail} /> : <p role="status">{text.loading}</p>}
      </Suspense></MapBoundary> : <DrawnRoad share={share()} moving={moving} label={text.picture} store={text.store} target={target} />}
    </div>
    <div className="trip-text">
      <span className="trip-label">{text.label}</span>
      {headline && <h3>{headline}{riding && <>, {text.still} {left(Math.max(0, trip.remaining_seconds - (performance.now() - seen.at) / 1000), locale)}</>}</h3>}
      {/* Spoken once for each step, not for every minute that passes. */}
      <p className="sr-only" role="status">{headline ?? text.steps.delivered}</p>
      {arrives && <p>{text.expected} {clock(arrives)}{trip.pace === "real" && ` ${text.to} ${clock(arrives + 15 * 60_000)}`}</p>}
      {cash && trip.state !== "delivered" && <p><strong>{desk ? text.collect(cash) : text.pay(cash)}</strong>{desk && <> <a href="#staff-cash">{text.record}</a></>}</p>}
      {trip.state === "arrived" && !(desk && cash) && <p>{desk ? text.confirm : text.waiting}</p>}
      {trip.state === "failed" && <p>{text.reason}: {trip.failed_reason}</p>}
      {trip.attempt > 1 && <p>{text.attempt} {trip.attempt}</p>}
      <ol className="trip-steps">{steps.map(([step, label], index) => <li key={step} aria-current={index === current ? "step" : undefined} data-done={index < current || undefined}>
        <span>{label}{index < current && <span className="sr-only"> ({text.done})</span>}</span>{times[step] && <time dateTime={times[step]}>{clock(times[step])}</time>}
      </li>)}</ol>
      <div className="toolbar">
        {map && <Button type="button" variant="outline" onClick={() => setTilted(!tilted)}>{tilted ? text.flat : text.tilt}</Button>}
        {trip.position && <Button type="button" variant="outline" onClick={() => { setBroken(false); setMapOpen(!map); }}>{map ? text.drawn : text.map}</Button>}
        {riding && <Button type="button" variant="outline" onClick={() => setMotion(!motion)}>{motion ? text.stop : text.go}</Button>}
      </div>
      {broken ? <p className="trip-note" role="status">{text.broken}</p> : map && row.place && <p className="trip-note">{desk ? text.aboutDesk(row.place) : text.about(row.place)}</p>}
    </div>
  </section>;
}

/** In place of the card until the trips are known: a parcel that left without a number is a simulated one. */
export function TripUnknown({ locale, shipment, seen, late, name }: { locale: Locale; shipment: { status: string; tracking: string | null }; seen?: Seen; late: boolean; name?: string }) {
  const text = copy[locale];
  if (!hasLeft(shipment) || shipment.tracking || (seen && !late)) return null;
  return <section className="trip" aria-label={name ?? text.label}>
    <div className="trip-text"><span className="trip-label">{text.label}</span>{late && <p role="alert">{text.unknown}</p>}</div>
  </section>;
}

/** What holds for every ride of the order, said once. */
export function TripNotes({ locale, seen, late }: { locale: Locale; seen?: Seen; late: boolean }) {
  const text = copy[locale];
  if (!seen?.deliveries.length) return null;
  return <>
    {late && <p role="alert">{text.late}</p>}
    <p className="trip-note">{text.honest}{seen.deliveries.some(({ trip }) => trip.state !== "returning" && !trip.position) && ` ${text.far}`}</p>
  </>;
}
