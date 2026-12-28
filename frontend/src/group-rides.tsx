import { useState } from "react";
import { Link } from "react-router";
import type { Locale } from "./api";
import { Badge } from "./components/ui/badge";
import { request, RequestError, useAdminData } from "./staff-request";
import { CardShapes, Loading, Nothing, WaitButton } from "./states";
import { storeName } from "./use-stores";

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

export function RideFacts({ ride, locale }: { ride: Ride; locale: Locale }) {
  const vi = locale === "vi";
  return <>
    <p><strong><time dateTime={ride.starts_at}>{rideTime(ride.starts_at, locale)}</time></strong> {vi ? "(giờ Việt Nam)" : "(Vietnam time)"}</p>
    <p>{vi ? "Xuất phát từ cửa hàng " : "Starts from the store in "}{storeName({ id: ride.store_id, code: "", name_vi: ride.store_vi, name_en: ride.store_en }, locale)}</p>
    <p>{vi ? "Khoảng " : "About "}{duration(ride.minutes, locale)} · {ride.km} km · {vi ? "Độ khó: " : "Level: "}{levels[ride.level][vi ? 0 : 1].toLowerCase()}</p>
  </>;
}

export function Rides({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  // Counts up after a signup or a cancel: the places and the list are asked again.
  const [asked, setAsked] = useState(0);
  const list = useAdminData<Ride[]>(`/rides?v=${asked}`);
  const account = useAdminData<Mine | null>(`/me/rides?v=${asked}`);
  const [ended, setEnded] = useState(false);
  const [busy, setBusy] = useState("");
  const [problem, setProblem] = useState<{ id: string; text: string }>();
  // null: no customer is signed in. undefined: not known yet.
  const mine = ended ? null : account.data;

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
      setAsked((count) => count + 1);
      setBusy("");
    }
  }

  // A cancelled ride is only in the customer's own answer.
  const own = new Map(mine?.rides.map((ride) => [ride.id, ride]));
  const rides = list.data && [...list.data.filter(({ id }) => !own.has(id)), ...own.values()]
    .sort((a, b) => Date.parse(a.starts_at) - Date.parse(b.starts_at));
  const gone = problem && rides && !rides.some(({ id }) => id === problem.id);

  return <>
    <h1>{vi ? "Đạp xe cùng Tori" : "Ride with Tori"}</h1>
    <p>{vi ? "Cửa hàng tổ chức các chuyến đạp chung. Đăng ký miễn phí, và hủy được cho đến giờ xuất phát." : "The shop leads group rides. Signing up is free, and you can cancel until the ride starts."}</p>
    {mine === null && !!rides?.length && <p className="notice" data-tone="info"><Link to="/account/login">{vi ? "Đăng nhập tài khoản khách hàng để đăng ký" : "Sign in with a customer account to sign up"}</Link></p>}
    {mine && !mine.verified && <p className="notice" data-tone="info">
      {vi ? "Bạn cần xác minh email trước khi đăng ký. " : "Verify your email before you sign up. "}
      <Link to="/account/forgot">{vi ? "Nhận thư đặt lại mật khẩu để xác minh" : "Get a password reset email to verify it"}</Link>
    </p>}
    {account.error && <p role="alert">{vi ? "Không tải được chuyến bạn đã đăng ký. Hãy tải lại trang." : "Could not load your rides. Reload the page."}</p>}
    {gone && <p role="alert">{problem.text}</p>}
    {list.error ? <p role="alert">{vi ? "Không tải được các chuyến." : "Could not load the rides."}</p>
      : !rides ? <Loading locale={locale}><CardShapes count={3} /></Loading>
      : !rides.length ? <Nothing next={<Link to="/stores">{vi ? "Xem cửa hàng" : "See our stores"}</Link>}>{vi ? "Chưa có chuyến nào sắp tới." : "No rides are planned yet."}</Nothing>
      : <ul className="grid list-none items-start gap-4 p-0 md:grid-cols-2 xl:grid-cols-3" aria-label={vi ? "Chuyến sắp tới" : "Coming rides"}>{rides.map((ride) => {
        const held = own.get(ride.id);
        const name = ride[`name_${locale}`];
        const full = !held && ride.left <= 0;
        return <li className="card" key={ride.id}>
          {held && <Badge variant={held.cancelled ? "warning" : "success"}>{held.cancelled ? vi ? "Đã hủy" : "Cancelled" : vi ? "Bạn đã đăng ký" : "You signed up"}</Badge>}
          <h2>{name}</h2>
          <RideFacts ride={ride} locale={locale} />
          <p className="whitespace-pre-line">{ride[`about_${locale}`]}</p>
          {held?.cancelled ? <p>{vi ? "Cửa hàng đã hủy chuyến này. Lý do: " : "The shop cancelled this ride. Reason: "}{held.reason}</p> : <>
            <p>{vi ? `Còn ${ride.left}/${ride.places} chỗ` : `${ride.left} of ${ride.places} places left`}</p>
            <div className="card-actions">
              <WaitButton variant={held ? "outline" : "default"} busy={busy === ride.id} disabled={!!busy || !mine?.verified || full}
                aria-label={`${held ? vi ? "Hủy đăng ký" : "Cancel signup" : full ? vi ? "Hết chỗ" : "Full" : vi ? "Đăng ký" : "Sign up"}: ${name}`}
                error={problem?.id === ride.id ? problem.text : undefined} onClick={() => void change(ride, !!held)}>
                {held ? vi ? "Hủy đăng ký" : "Cancel signup" : full ? vi ? "Hết chỗ" : "Full" : vi ? "Đăng ký" : "Sign up"}
              </WaitButton>
            </div>
          </>}
        </li>;
      })}</ul>}
  </>;
}
