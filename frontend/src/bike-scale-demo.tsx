import type { BikeMedia, Locale } from "./api";
import { Viewer } from "./media";
import { usePageTitle } from "./page-title";
import "./bike-scale-demo.css";

const media: BikeMedia = {
  glb_path: "/pilot/road.glb",
  poster_path: "/pilot/road-poster.webp",
  angle_paths: ["/pilot/road-side.webp"],
  reference_size: null,
};
const quickLookMedia: BikeMedia = { ...media, poster_path: media.angle_paths[0], angle_paths: [] };

export function BikeScaleDemo({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const name = vi ? "Xe đạp đường trường mẫu" : "Road bike scale demo";
  const quickLook = /\biPhone\b/.test(navigator.userAgent) && document.createElement("a").relList.supports("ar");
  usePageTitle(name);
  return <>
    <h1>{name}</h1>
    <p>{vi ? "Đây là xe mẫu không thương hiệu, không phải mẫu xe đang bán." : "This is an unbranded demonstration bike, not a model for sale."}</p>
    {quickLook && <figure className="bike-quick-look">
      <a href="/pilot/road.usdz#allowsContentScaling=0" rel="ar" aria-labelledby="bike-quick-look-label">
        <img src="/pilot/road-poster-640.webp" srcSet="/pilot/road-poster-640.webp 640w, /pilot/road-poster.webp 1440w"
          sizes="100vw" width={640} height={400} alt={name} />
      </a>
      <figcaption className="button inverse" id="bike-quick-look-label">{vi ? "Đặt xe vào phòng bạn (AR)" : "Place the bike in your room (AR)"}</figcaption>
    </figure>}
    <Viewer media={quickLook ? quickLookMedia : media} name={name} locale={locale} />
  </>;
}
