import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router";
import type { Locale } from "./api";
import { Badge } from "./components/ui/badge";
import { Button } from "./components/ui/button";
import { request, RequestError, useAdminData } from "./staff-request";
import { ErrorState, Nothing, PageHeader, Rows, show, WaitButton } from "./states";
import { storeName } from "./use-stores";
import "./group-rides.css";

export type Level = "easy" | "medium" | "hard";
export type Ride = {
  id: string; store_id: number; store_vi: string; store_en: string; name_vi: string; name_en: string; about_vi: string; about_en: string;
  starts_at: string; minutes: number; km: number; level: Level; places: number; left: number;
};
type MyRide = Ride & { cancelled: boolean; reason: string | null };
type Mine = { verified: boolean; rides: MyRide[] };

export const levels: Record<Level, [string, string]> = { easy: ["Dễ", "Easy"], medium: ["Vừa", "Medium"], hard: ["Khó", "Hard"] };

export const rideTime = (at: string, locale: Locale) => new Intl.DateTimeFormat(locale === "vi" ? "vi-VN" : "en-US",
  { weekday: "long", day: "numeric", month: "numeric", year: "numeric", hour: "2-digit", minute: "2-digit", timeZone: "Asia/Ho_Chi_Minh" }).format(new Date(at));

function duration(minutes: number, locale: Locale) {
  const vi = locale === "vi";
  const hours = Math.floor(minutes / 60);
  return [hours && `${hours} ${vi ? "giờ" : "h"}`, minutes % 60 && `${minutes % 60} ${vi ? "phút" : "min"}`].filter(Boolean).join(" ");
}

function rideStore(ride: Ride, locale: Locale) {
  return storeName({ id: ride.store_id, code: "", name_vi: ride.store_vi, name_en: ride.store_en }, locale);
}

export function RideFacts({ ride, locale }: { ride: Ride; locale: Locale }) {
  const vi = locale === "vi";
  return <>
    <p><strong><time dateTime={ride.starts_at}>{rideTime(ride.starts_at, locale)}</time></strong> {vi ? "(giờ Việt Nam)" : "(Vietnam time)"}</p>
    <p>{vi ? "Xuất phát từ cửa hàng " : "Starts from the store in "}{rideStore(ride, locale)}</p>
    <p>{vi ? "Khoảng " : "About "}{duration(ride.minutes, locale)} · {ride.km} km · {vi ? "Độ khó: " : "Level: "}{levels[ride.level][vi ? 0 : 1].toLowerCase()}</p>
  </>;
}

export function Rides({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const [params] = useSearchParams();
  const selected = params.get("ride");
  const selectedHeading = useRef<HTMLHeadingElement>(null);
  const focused = useRef<string | null>(null);
  // Counts up after a signup or a cancel: the places and the list are asked again.
  const [asked, setAsked] = useState(0);
  const list = useAdminData<Ride[]>(`/rides?v=${asked}`);
  const account = useAdminData<Mine | null>(`/me/rides?v=${asked}`);
  const [ended, setEnded] = useState(false);
  const [busy, setBusy] = useState("");
  const [problem, setProblem] = useState<{ id: string; text: string }>();
  // null: no customer is signed in. undefined: not known yet.
  const mine = ended ? null : account.data;
  const refresh = () => setAsked((count) => count + 1);
  const date = new Intl.DateTimeFormat(vi ? "vi-VN" : "en-US",
    { weekday: "long", day: "numeric", month: "short", year: "numeric", timeZone: "Asia/Ho_Chi_Minh" });
  const start = new Intl.DateTimeFormat(vi ? "vi-VN" : "en-US",
    { hour: "2-digit", minute: "2-digit", timeZone: "Asia/Ho_Chi_Minh" });

  useEffect(() => {
    if (selected && selectedHeading.current && focused.current !== selected) {
      selectedHeading.current.focus();
      focused.current = selected;
    }
  }, [selected, list.data, account.data]);

  async function change(ride: Ride, joined: boolean) {
    if (busy) return;
    setBusy(ride.id);
    setProblem(undefined);
    try {
      await request(`/rides/${ride.id}/signup`, { method: joined ? "DELETE" : "PUT" });
    } catch (failure) {
      const known = failure instanceof RequestError ? failure : undefined;
      if (known?.status === 401) setEnded(true);
      setProblem({ id: ride.id, text: known?.status === 401 ? vi ? "Phiên đăng nhập đã hết. Hãy đăng nhập lại." : "Your session has ended. Sign in again."
        : known?.code === "ride_full" ? vi ? "Chuyến này vừa hết chỗ." : "This ride just filled up."
        : known?.code === "ride_started" ? vi ? "Chuyến này đã xuất phát." : "This ride has already started."
        : known?.code === "ride_cancelled" ? vi ? "Cửa hàng vừa hủy chuyến này." : "The shop just cancelled this ride."
        : vi ? "Chưa lưu được. Hãy thử lại." : "Could not save. Try again." });
    } finally {
      refresh();
      setBusy("");
    }
  }

  // A cancelled ride is only in the customer's own answer.
  const own = new Map(mine?.rides.map((ride) => [ride.id, ride]));
  const rides = list.data && [...list.data.filter(({ id }) => !own.has(id)), ...own.values()]
    .sort((a, b) => Date.parse(a.starts_at) - Date.parse(b.starts_at));
  const gone = problem && rides && !rides.some(({ id }) => id === problem.id);

  const retry = (refreshing: boolean) => <Button variant="outline" onClick={refresh} loading={refreshing}>{vi ? "Thử lại" : "Try again"}</Button>;

  return <section className="group-rides">
    <PageHeader title={vi ? "Đạp xe cùng Tori" : "Ride with Tori"}
      description={vi ? "Đăng ký miễn phí. Bạn có thể hủy trước giờ xuất phát." : "Sign up for free. You can cancel until the ride starts."} />
    {!list.error && account.error && <ErrorState
      title={vi ? "Không tải được chuyến bạn đã đăng ký" : "Couldn’t load your signups"} action={retry(account.refreshing)} />}
    {gone && <p role="alert">{problem.text}</p>}
    {list.error ? <ErrorState title={vi ? "Không tải được chuyến" : "Couldn’t load rides"} action={retry(list.refreshing)} />
      : !rides ? <><p role="status" className="sr-only">{vi ? "Đang tải chuyến…" : "Loading rides…"}</p><Rows count={3} /></>
      : !rides.length ? <Nothing next={<Link to="/stores">{vi ? "Xem cửa hàng" : "See our stores"}</Link>}>{vi ? "Chưa có chuyến sắp tới" : "No upcoming rides"}</Nothing>
      : <ul className="group-ride-list" aria-label={vi ? "Chuyến sắp tới" : "Coming rides"}>{rides.map((ride) => {
        const held = own.get(ride.id);
        const name = ride[`name_${locale}`];
        const full = !held && ride.left <= 0;
        const needsEmail = !full && !held && mine && !mine.verified;
        const signIn = vi ? "Đăng nhập để đăng ký" : "Sign in to join";
        const action = held ? vi ? "Hủy đăng ký" : "Cancel signup" : full ? vi ? "Hết chỗ" : "Full" : vi ? "Đăng ký" : "Sign up";
        const startsAt = new Date(ride.starts_at);
        return <li className="group-ride-card" key={ride.id}>
          <div className="group-ride-head">
            <p>{rideStore(ride, locale)} <span aria-hidden="true">·</span> <time dateTime={ride.starts_at}>{date.format(startsAt)}</time></p>
            <h2 ref={selected === ride.id ? selectedHeading : undefined} tabIndex={selected === ride.id ? -1 : undefined}>{name}</h2>
            {held && <Badge variant={held.cancelled ? "warning" : "success"}>{held.cancelled ? vi ? "Đã hủy" : "Cancelled" : vi ? "Bạn đã đăng ký" : "You signed up"}</Badge>}
          </div>
          <dl className="group-ride-facts">
            <div><dt>{vi ? "Xuất phát" : "Start"}</dt><dd><time dateTime={ride.starts_at}>{start.format(startsAt)}</time> <span>({vi ? "giờ Việt Nam" : "Vietnam time"})</span></dd></div>
            <div><dt>{vi ? "Quãng đường" : "Distance"}</dt><dd>{ride.km} km</dd></div>
            <div><dt>{vi ? "Thời lượng" : "Duration"}</dt><dd>{duration(ride.minutes, locale)}</dd></div>
            <div><dt>{vi ? "Độ khó" : "Level"}</dt><dd>{levels[ride.level][vi ? 0 : 1]}</dd></div>
          </dl>
          <p className="group-ride-about">{ride[`about_${locale}`]}</p>
          <div className="group-ride-action">
            {held?.cancelled ? <p>{vi ? "Cửa hàng đã hủy chuyến này. Lý do: " : "The shop cancelled this ride. Reason: "}{held.reason}</p> : <>
              <p>{vi ? `Còn ${ride.left}/${ride.places} chỗ` : `${ride.left} of ${ride.places} places left`}</p>
              {!full && mine === null
                ? <Button render={<Link to="/account/login" state={{ rideId: ride.id }} />} aria-label={`${signIn}: ${name}`}>{signIn}</Button>
                : needsEmail
                  ? <Link to="/account/forgot">{vi ? "Xác minh email để đăng ký" : "Verify your email to sign up"}</Link>
                  : <WaitButton variant={held ? "outline" : "default"} busy={busy === ride.id} disabled={!!busy || !mine?.verified || full}
                    aria-label={`${action}: ${name}`} onClick={() => void change(ride, !!held)}>{action}</WaitButton>}
            </>}
            {problem?.id === ride.id && <p role="alert" ref={show}>{problem.text}</p>}
          </div>
        </li>;
      })}</ul>}
  </section>;
}
