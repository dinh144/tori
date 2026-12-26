import { useState, type ComponentProps, type ReactNode } from "react";
import { Link } from "react-router";
import { formatPrice, type Locale } from "./api";
import { useCart } from "./cart";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { Viewer } from "./media";
import { request, useAdminData } from "./staff-request";
import { Loading, Nothing, WaitButton } from "./states";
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

export function AddItem({ bike, locale, sku }: { bike: string; locale: Locale; sku?: string }) {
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
