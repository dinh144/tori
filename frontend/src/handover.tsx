import { useState, type ComponentProps, type ReactNode } from "react";
import { Link } from "react-router";
import { formatPrice } from "./api";
import { Button } from "./components/ui/button";
import { Viewer } from "./media";
import { useAdminData } from "./staff-request";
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

export function PartViewer({ path, addItem, stage = (photos) => photos(), ...viewer }: ComponentProps<typeof Viewer> & {
  path: string | null; addItem?: (sku: string) => ReactNode; stage?: (photos: (stand?: ComponentProps<typeof Viewer>["stand"]) => ReactNode) => ReactNode;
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
          {!item.available ? <p>{vi ? "Chưa thể mua" : "Unavailable"}</p> : addItem?.(item.sku)}
        </div>)}
        {point.services.map(service => <p key={service.code}><Link to={"/workshop?service=" + encodeURIComponent(service.code)}>{service[locale]}</Link></p>)}
      </div>}
      <Link to="/workshop">{vi ? "Kiểm tra tại xưởng" : "Workshop inspection"}</Link>
    </section>}
  </div>;
}
