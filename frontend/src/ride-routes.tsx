import { Fragment, lazy, Suspense, useCallback, useMemo, useState, useSyncExternalStore } from "react";
import { Link } from "react-router";
import type { Locale } from "./api";
import { Button } from "./components/ui/button";
import { MapBoundary, onTheme } from "./delivery-trip";
import { gpx, kilometres, minutes, rideRoad, rides, warning, type Ride } from "./rides";
import { Nothing, PageHeader } from "./states";
import "./ride-routes.css";

const TripMap = lazy(() => import("./trip-map"));
const noShare = () => 0;

function RideCard({ ride, locale, open, toggle }: { ride: Ride; locale: Locale; open: boolean; toggle: () => void }) {
  const vi = locale === "vi";
  const title = `route-name-${ride.id}`;
  const length = new Intl.NumberFormat(vi ? "vi-VN" : "en-GB", { maximumFractionDigits: 1, minimumFractionDigits: 1 }).format(kilometres(ride));
  return <article className="route-choice" aria-labelledby={title} data-open={open || undefined}>
    <h2 id={title}>{ride.name[locale]}</h2>
    <p className="route-measures"><span>{length} km</span><span>{vi ? `khoảng ${minutes(ride)} phút` : `about ${minutes(ride)} minutes`}</span></p>
    <Button variant="outline" aria-expanded={open} aria-controls={open ? "route-details" : undefined} aria-describedby={title} onClick={toggle}>
      {open ? (vi ? "Đóng bản đồ" : "Close map") : vi ? "Xem bản đồ" : "View map"}
    </Button>
  </article>;
}

function RideDetails({ ride, locale }: { ride: Ride; locale: Locale }) {
  const vi = locale === "vi";
  const [broken, setBroken] = useState(false);
  const theme = useSyncExternalStore(onTheme, () => document.documentElement.dataset.theme);
  const fail = useCallback(() => setBroken(true), []);
  const road = useMemo(() => rideRoad(ride), [ride]);
  const name = ride.name[locale];
  return <section className="route-details" id="route-details" aria-label={name}>
    {broken ? <p role="alert">{vi ? "Không mở được bản đồ. Bạn vẫn có thể tải GPX." : "Map unavailable. You can still download the GPX."}</p>
      : <div className="trip"><div className="trip-view" data-map><MapBoundary onFail={fail}><Suspense fallback={<p role="status">{vi ? "Đang mở bản đồ…" : "Opening map…"}</p>}>
        <TripMap key={`${locale}:${theme}`} locale={locale} road={road} share={noShare} stand={0} tilted={false} store={vi ? "Cửa hàng Tori" : "Tori store"} title={vi ? `Bản đồ cung đường ${name}` : `Map of the ride ${name}`} onFail={fail} />
      </Suspense></MapBoundary></div></div>}
    <dl className="route-facts">
      <div><dt>{vi ? "Loại đường" : "Roads"}</dt><dd>{ride.surface[locale]}</dd></div>
      <div><dt>{vi ? "Xe phù hợp" : "Suits"}</dt><dd>{ride.bike[locale]}</dd></div>
      <div><dt>{vi ? "Đi qua" : "Passes"}</dt><dd>{ride.via[locale]}</dd></div>
    </dl>
    <a className="link" href={`data:application/gpx+xml;charset=utf-8,${encodeURIComponent(gpx(ride, locale))}`} download={`tori-${ride.id}.gpx`} aria-describedby={`route-name-${ride.id}`}>{vi ? "Tải tệp GPX" : "Download GPX"}</a>
    <p className="route-credit">{vi ? "Đường vẽ từ dữ liệu bản đồ " : "Lines drawn from map data "}<a className="link" href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">© OpenStreetMap contributors</a> (ODbL).</p>
  </section>;
}

export function RideRoutes({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const [selected, setSelected] = useState<Ride["id"]>();
  const longer = rides.length > 0 && rides.every((ride) => minutes(ride) > 30);
  return <div className="routes-page">
    <PageHeader title={vi ? "Cung đường quanh TP.HCM" : "Ho Chi Minh City loops"}
      description={vi ? "Các vòng đạp xuất phát và kết thúc tại cửa hàng Tori TP. Hồ Chí Minh. Vị trí cửa hàng là mô phỏng cho đồ án môn học." : "Loops that start and end at the Tori store in Ho Chi Minh City. The store's position is simulated for coursework."} />
    <p className="routes-warning">{warning[locale]}</p>
    <div className="routes-visit">
      {longer && <p>{vi ? "Các vòng này dài hơn buổi thử xe 30 phút." : "These loops take longer than a 30-minute test ride."}</p>}
      <Button variant="outline" render={<Link to="/test-ride?store=hcmc" />}>{vi ? "Đặt lịch thử xe tại đây" : "Book a test ride here"}</Button>
    </div>
    {rides.length === 0 ? <Nothing>{vi ? "Chưa có cung đường" : "No routes yet"}</Nothing>
      : <div className="routes-grid" role="group" aria-label={vi ? "So sánh cung đường" : "Compare routes"}>
        {rides.map((ride) => <Fragment key={ride.id}>
          <RideCard ride={ride} locale={locale} open={selected === ride.id} toggle={() => setSelected(selected === ride.id ? undefined : ride.id)} />
          {selected === ride.id && <RideDetails ride={ride} locale={locale} />}
        </Fragment>)}
      </div>}
  </div>;
}
