import type { BikeMedia, Locale } from "./api";
import { Viewer } from "./media";
import { PageHeader } from "./states";
import { usePageTitle } from "./page-title";
import "./bike-scale-demo.css";

const media: BikeMedia = {
  glb_path: "/pilot/road.glb",
  poster_path: "/pilot/road-poster.webp",
  angle_paths: ["/pilot/road-side.webp"],
  reference_size: null,
};

export function BikeScaleDemo({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const name = vi ? "Xem xe mẫu 3D" : "Explore a sample bike in 3D";
  const quickLook = /\biPhone\b/.test(navigator.userAgent) && document.createElement("a").relList.supports("ar");
  usePageTitle(name);
  return <section className="bike-scale-demo">
    <PageHeader title={name} description={vi ? "Đây là xe mẫu không thương hiệu, không bán."
      : "This is an unbranded demonstration bike and is not for sale."} />
    <Viewer media={media} name={name} locale={locale} viewLabels={vi ? ["Góc nghiêng", "Nhìn ngang"] : ["Angled view", "Side view"]}
      extraControl={quickLook && <a className="button inverse" href="/pilot/road.usdz#allowsContentScaling=0" rel="ar">
        <img src="/pilot/road-poster-640.webp" alt="" />
        <span>{vi ? "Đặt xe trong phòng" : "View in your room"}</span>
      </a>} />
  </section>;
}
