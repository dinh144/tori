import { useRef, useState, type FormEvent } from "react";
import { flushSync } from "react-dom";
import { useSearchParams } from "react-router";
import type { Locale } from "./api";
import {
  interfaceLabels,
  interfaceList,
  parseOptionalCoords,
  type InterfaceKind,
} from "./admin-catalogue-fit-helpers";
import type { BikeSummary } from "./admin-size-rules";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { NativeSelect } from "./components/ui/native-select";
import { ConfirmButton, useLeaveQuestion } from "./confirm-button";
import { useReducedMotion } from "./hooks/use-viewport";
import { bikeFieldOfView, loadModelScene, modelPath, models } from "./live-model";
import { request, RequestError, useAdminData } from "./staff-request";
import { saved } from "./staff-saved";
import { ErrorState, Loading, Nothing, PageHeader, WaitButton } from "./states";
import "./admin-hotspots.css";

type VariantOption = {
  id: number;
  sku: string;
  size: string | null;
  finish: string | null;
  revision: number;
  archived: boolean;
};

type MediaOption = {
  id: number;
  version: string;
  finish_name: string | null;
  glb_path: string | null;
  poster_path: string;
  photo_reviewed: boolean;
  model_reviewed: boolean;
};

type PartOption = {
  sku: string;
  product_slug: string;
  name_vi: string;
  name_en: string;
  category: string;
};

type ServiceOption = {
  code: string;
  name_vi: string;
  name_en: string;
  active: boolean;
};

type Hotspot = {
  id: number;
  variant_id: number;
  variant_sku: string;
  variant_size: string | null;
  variant_finish: string | null;
  variant_revision: number;
  revision: number;
  media_id: number;
  glb_path: string | null;
  reviewed: boolean;
  reviewed_at: string | null;
  vi: string;
  en: string;
  interface: InterfaceKind;
  position: [number, number, number] | null;
  dimension: string | null;
  skus: string[];
  services: string[];
};

type BikeHotspotsResponse = {
  slug: string;
  name_vi: string;
  name_en: string;
  variants: VariantOption[];
  media: MediaOption[];
  hotspots: Hotspot[];
  part_options: PartOption[];
  service_options: ServiceOption[];
};

function mapHotspotError(failure: unknown, vi: boolean): string {
  if (failure instanceof RequestError) {
    switch (failure.code) {
      case "unknown_part_sku":
        return vi
          ? `Mã phụ tùng không hợp lệ: ${String((failure.detail?.skus as string[] | undefined)?.join(", ") ?? "")}`
          : `These part SKUs are not valid: ${String((failure.detail?.skus as string[] | undefined)?.join(", ") ?? "")}`;
      case "unknown_service_code":
        return vi
          ? `Dịch vụ không hợp lệ: ${String((failure.detail?.codes as string[] | undefined)?.join(", ") ?? "")}`
          : `These service codes are not valid: ${String((failure.detail?.codes as string[] | undefined)?.join(", ") ?? "")}`;
      case "invalid_bike_variant":
        return vi ? "Phiên bản xe không hợp lệ." : "Invalid bike variant.";
      case "invalid_product_media":
        return vi ? "Media không khớp với màu xe." : "Media does not match the variant finish.";
      case "product_media_required":
        return vi
          ? "Phiên bản/màu xe này chưa có bản ghi media để gắn điểm bấm."
          : "This bike or finish has no product media record to attach hotspots to.";
      default:
        break;
    }
  }
  return vi ? "Không thể lưu điểm bấm 3D." : "Could not save 3D hotspot.";
}

function HotspotForm({
  slug,
  data,
  editing,
  vi,
  variantId,
  mediaId,
  hasMatchingMedia,
  busy,
  setBusy,
  onSaved,
  onCancel,
  onTyped,
}: {
  slug: string;
  data: BikeHotspotsResponse;
  editing: Hotspot | null;
  vi: boolean;
  variantId: string;
  mediaId: string;
  hasMatchingMedia: boolean;
  busy: boolean;
  setBusy: (busy: boolean) => void;
  onSaved: () => void;
  onCancel: () => void;
  onTyped: () => void;
}) {
  const [labelVi, setLabelVi] = useState(editing?.vi ?? "");
  const [labelEn, setLabelEn] = useState(editing?.en ?? "");
  const [iface, setIface] = useState<InterfaceKind>(editing?.interface ?? "handlebar_clamp");
  const [dimension, setDimension] = useState(editing?.dimension ?? "");
  const [posX, setPosX] = useState(editing?.position ? String(editing.position[0]) : "");
  const [posY, setPosY] = useState(editing?.position ? String(editing.position[1]) : "");
  const [posZ, setPosZ] = useState(editing?.position ? String(editing.position[2]) : "");
  const [selectedSkus, setSelectedSkus] = useState<string[]>(editing?.skus ?? []);
  const [skuSearch, setSkuSearch] = useState("");
  const [selectedServices, setSelectedServices] = useState<string[]>(editing?.services ?? []);
  const [reviewed, setReviewed] = useState(editing?.reviewed ?? true);
  const [syncRevision, setSyncRevision] = useState(true);
  const [errorText, setErrorText] = useState("");

  const term = skuSearch.trim().toLowerCase();
  const filteredParts = term ? data.part_options.filter((part) => {
    if (selectedSkus.includes(part.sku)) return false;
    return (
      part.sku.toLowerCase().includes(term)
      || part.name_vi.toLowerCase().includes(term)
      || part.name_en.toLowerCase().includes(term)
      || part.category.toLowerCase().includes(term)
    );
  }).slice(0, 30) : [];

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    if (!hasMatchingMedia) {
      setErrorText(
        vi
          ? "Phiên bản/màu xe này chưa có bản ghi media để gắn điểm bấm."
          : "This bike or finish has no product media record to attach hotspots to.",
      );
      return;
    }
    if (!labelVi.trim() || !labelEn.trim()) {
      setErrorText(vi ? "Vui lòng nhập chú thích tiếng Việt và tiếng Anh." : "Enter both Vietnamese and English captions.");
      return;
    }
    const coords = parseOptionalCoords(posX, posY, posZ, vi);
    if (!coords.ok) {
      setErrorText(coords.message);
      return;
    }
    setBusy(true);
    setErrorText("");
    const payload = {
      variant_id: Number(variantId),
      media_id: mediaId ? Number(mediaId) : null,
      vi: labelVi.trim(),
      en: labelEn.trim(),
      interface: iface,
      position: coords.value,
      dimension: dimension.trim() || null,
      skus: selectedSkus,
      services: selectedServices,
      reviewed,
      ...(editing ? { sync_revision: syncRevision } : {}),
    };
    try {
      const path = editing
        ? `/admin/bikes/${encodeURIComponent(slug)}/hotspots/${editing.id}`
        : `/admin/bikes/${encodeURIComponent(slug)}/hotspots`;
      await request<Hotspot>(path, {
        method: editing ? "PATCH" : "POST",
        body: JSON.stringify(payload),
      });
      saved(editing ? (vi ? "Đã cập nhật điểm bấm." : "Hotspot updated.") : (vi ? "Đã thêm điểm bấm." : "Hotspot added."));
      onSaved();
    } catch (failure) {
      setErrorText(mapHotspotError(failure, vi));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="admin-panel staff-panels" onInput={onTyped} onSubmit={(e) => void submit(e)} noValidate>
      <h2 id="hotspot-editor" tabIndex={-1}>{editing ? (vi ? `Sửa điểm bấm #${editing.id}` : `Edit hotspot #${editing.id}`) : (vi ? "Thêm điểm bấm 3D" : "Add 3D hotspot")}</h2>
      <fieldset disabled={busy}>
        <div className="hotspot-pair">
          <label>
            {vi ? "Chú thích tiếng Việt" : "Vietnamese caption"}
            <Input value={labelVi} required maxLength={180} placeholder="Ghi đông" onChange={(e) => setLabelVi(e.target.value)} />
          </label>
          <label>
            {vi ? "Chú thích tiếng Anh" : "English caption"}
            <Input value={labelEn} required maxLength={180} placeholder="Handlebar" onChange={(e) => setLabelEn(e.target.value)} />
          </label>
          <label>
            {vi ? "Vị trí lắp đặt" : "Mounting interface"}
            <NativeSelect value={iface} onChange={(e) => setIface(e.target.value as InterfaceKind)}>
              {interfaceList.map((key) => (
                <option key={key} value={key}>{interfaceLabels[key][vi ? 0 : 1]}</option>
              ))}
            </NativeSelect>
          </label>
          <label>
            {vi ? "Thông số / kích thước (tùy chọn)" : "Dimension note (optional)"}
            <Input value={dimension} maxLength={180} placeholder="31.8 mm" onChange={(e) => setDimension(e.target.value)} />
          </label>
        </div>

        <fieldset>
          <legend>{vi ? "Tọa độ 3D (m, tùy chọn)" : "3D coordinates (m, optional)"}</legend>
          <div className="catalog-coords-grid">
            <label>X<Input type="number" step="any" min={-10} max={10} value={posX} onChange={(e) => setPosX(e.target.value)} /></label>
            <label>Y<Input type="number" step="any" min={-10} max={10} value={posY} onChange={(e) => setPosY(e.target.value)} /></label>
            <label>Z<Input type="number" step="any" min={-10} max={10} value={posZ} onChange={(e) => setPosZ(e.target.value)} /></label>
          </div>
        </fieldset>

        <details className="hotspot-links">
          <summary>{vi ? "Phụ tùng liên kết" : "Linked parts"} ({selectedSkus.length})</summary>
          <label>
            {vi ? "Tìm & thêm phụ tùng liên kết (SKU)" : "Search & link part SKUs"}
            <Input
              type="search"
              value={skuSearch}
              placeholder={vi ? "Tên hoặc SKU phụ tùng..." : "Part name or SKU..."}
              onChange={(e) => setSkuSearch(e.target.value)}
            />
          </label>
          {selectedSkus.length > 0 && (
            <div className="catalog-badges" role="group" aria-label={vi ? "Phụ tùng đã chọn" : "Linked parts"}>
              {selectedSkus.map((sku) => (
                <span className="service-badge catalog-chip" key={sku}>
                  <span>{sku}</span>
                  <button
                    type="button"
                    aria-label={vi ? `Bỏ ${sku}` : `Remove ${sku}`}
                    onClick={() => { setSelectedSkus((list) => list.filter((s) => s !== sku)); onTyped(); }}
                  >
                    ×
                  </button>
                </span>
              ))}
            </div>
          )}
          {term && filteredParts.length === 0 && <Nothing>{vi ? "Không tìm thấy phụ tùng phù hợp." : "No matching parts."}</Nothing>}
          {filteredParts.length > 0 && <div className="hotspot-part-results">
            {filteredParts.map((part) => (
              <Button
                key={part.sku}
                type="button"
                variant="outline"
                onClick={() => setSelectedSkus((list) => [...list, part.sku])}
              >
                + {vi ? part.name_vi : part.name_en} ({part.sku})
              </Button>
            ))}
          </div>}
        </details>

        {data.service_options.length > 0 && (
          <details className="hotspot-links">
            <summary>{vi ? "Dịch vụ xưởng liên kết" : "Linked workshop services"} ({selectedServices.length})</summary>
            <div className="catalog-badges">
              {data.service_options.map((service) => (
                <label className="catalog-check" key={service.code}>
                  <input
                    type="checkbox"
                    checked={selectedServices.includes(service.code)}
                    onChange={(e) =>
                      setSelectedServices((list) =>
                        e.target.checked
                          ? [...list, service.code]
                          : list.filter((code) => code !== service.code),
                      )
                    }
                  />
                  <span>{vi ? service.name_vi : service.name_en}</span>
                </label>
              ))}
            </div>
          </details>
        )}

        <div className="catalog-badges">
          <label className="catalog-check">
            <input type="checkbox" checked={reviewed} onChange={(e) => setReviewed(e.target.checked)} />
            <span>{vi ? "Đã duyệt (hiển thị trên trang sản phẩm)" : "Reviewed (visible on product page)"}</span>
          </label>
          {editing && (
            <label className="catalog-check">
              <input type="checkbox" checked={syncRevision} onChange={(e) => setSyncRevision(e.target.checked)} />
              <span>{vi ? "Đồng bộ phiên bản xe hiện tại" : "Sync to current variant revision"}</span>
            </label>
          )}
        </div>

        {errorText && <p role="alert" className="notice">{errorText}</p>}

        <div className="catalog-card-actions">
          <WaitButton type="submit" busy={busy} disabled={!hasMatchingMedia}>
            {editing ? (vi ? "Lưu điểm bấm" : "Save hotspot") : (vi ? "Thêm điểm bấm" : "Add hotspot")}
          </WaitButton>
          {editing && (
            <Button type="button" variant="outline" disabled={busy} onClick={onCancel}>
              {vi ? "Hủy sửa" : "Cancel edit"}
            </Button>
          )}
        </div>
      </fieldset>
    </form>
  );
}

export function AdminHotspots({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const reducedMotion = useReducedMotion();
  const [params, setParams] = useSearchParams();
  const [bikesVersion, setBikesVersion] = useState(0);
  const [version, setVersion] = useState(0);
  const [chosenVariant, setChosenVariant] = useState("");
  const [mediaId, setMediaId] = useState("");
  const [editing, setEditing] = useState<Hotspot | null>(null);
  const [previewOpen, setPreviewOpen] = useState(false);
  const [scene, setScene] = useState<Awaited<ReturnType<typeof loadModelScene>>>();
  const [sceneError, setSceneError] = useState(false);
  const [busy, setBusy] = useState(false);
  const [deleteError, setDeleteError] = useState("");

  const bikesState = useAdminData<BikeSummary[]>(`/admin/size-rules?v=${bikesVersion}`);
  const requestedSlug = params.get("bike") ?? "";
  const selectedSlug = bikesState.data?.some((b) => b.slug === requestedSlug)
    ? requestedSlug
    : bikesState.data?.[0]?.slug ?? "";

  const dataState = useAdminData<BikeHotspotsResponse>(
    selectedSlug ? `/admin/bikes/${encodeURIComponent(selectedSlug)}/hotspots?v=${version}` : null,
  );

  const data = dataState.data;
  const variant = data?.variants.find((item) => String(item.id) === chosenVariant) ?? data?.variants[0];
  const variantId = variant ? String(variant.id) : "";
  const matchingMedia = variant ? data?.media.filter((item) => item.finish_name === null || item.finish_name === variant.finish) ?? [] : [];
  // Match the server's order when the media selector is set to automatic.
  const previewMedia = matchingMedia.find((item) => String(item.id) === mediaId)
    ?? [...matchingMedia].sort((a, b) => Number(b.photo_reviewed) - Number(a.photo_reviewed)
      || Number(b.finish_name !== null) - Number(a.finish_name !== null) || b.id - a.id)[0];
  const previewGlb = previewMedia?.glb_path ?? (selectedSlug && models[selectedSlug] ? modelPath(selectedSlug) : null);
  const previewOrbit = models[selectedSlug] ?? "0deg 82deg auto";

  const form = `${selectedSlug}:${editing?.id ?? "new"}:${version}`;
  const typedIn = useRef("");
  const { leave, question } = useLeaveQuestion(locale);

  function editHotspot(spot: Hotspot) {
    leave(spot.id !== editing?.id && typedIn.current === form, () => {
      if (spot.id !== editing?.id) typedIn.current = "";
      setChosenVariant(String(spot.variant_id));
      setMediaId(String(spot.media_id));
      setSceneError(false);
      flushSync(() => setEditing(spot));
      document.getElementById("hotspot-editor")?.focus();
    });
  }

  async function togglePreview() {
    if (previewOpen) {
      setPreviewOpen(false);
      return;
    }
    setPreviewOpen(true);
    setSceneError(false);
    if (!scene) {
      try {
        setScene(await loadModelScene(false));
      } catch {
        setSceneError(true);
      }
    }
  }

  async function deleteHotspot(id: number) {
    if (!selectedSlug || busy) return;
    setBusy(true);
    setDeleteError("");
    try {
      await request<void>(`/admin/bikes/${encodeURIComponent(selectedSlug)}/hotspots/${id}`, {
        method: "DELETE",
      });
      if (editing?.id === id) setEditing(null);
      setVersion((v) => v + 1);
      saved(vi ? "Đã xóa điểm bấm." : "Hotspot deleted.");
    } catch {
      setDeleteError(vi ? "Không thể xóa điểm bấm." : "Could not delete hotspot.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="hotspots-page">
      <PageHeader title={vi ? "Điểm bấm trên xe 3D" : "3D bike hotspots"} />

      {bikesState.error && !bikesState.refreshing ? (
        <ErrorState title={vi ? "Không tải được danh sách xe." : "Could not load bikes."}
          action={<Button variant="outline" onClick={() => setBikesVersion((v) => v + 1)}>{vi ? "Thử lại" : "Retry"}</Button>} />
      ) : !bikesState.data ? (
        <Loading locale={locale} rows={4} />
      ) : bikesState.data.length === 0 ? (
        <Nothing>{vi ? "Chưa có xe đạp nào trong danh mục." : "No bikes in catalogue yet."}</Nothing>
      ) : (
        <>
          <section className="admin-panel">
            <div className="hotspot-scope">
              <label>
                {vi ? "Chọn mẫu xe" : "Select bike"}
                <NativeSelect value={selectedSlug} disabled={busy} onChange={(e) => {
                  const bike = e.target.value;
                  leave(typedIn.current === form, () => {
                    typedIn.current = "";
                    setParams({ bike }, { replace: true });
                    setChosenVariant("");
                    setMediaId("");
                    setEditing(null);
                    setPreviewOpen(false);
                    setDeleteError("");
                  });
                }}>
                  {bikesState.data.map((bike) => <option key={bike.slug} value={bike.slug}>{vi ? bike.name_vi : bike.name_en}</option>)}
                </NativeSelect>
              </label>
              {data && <>
                <label>
                  {vi ? "Phiên bản xe" : "Bike variant"}
                  <NativeSelect value={variantId} disabled={busy || !data.variants.length} onChange={(e) => {
                    setChosenVariant(e.target.value);
                    const next = data.variants.find((item) => String(item.id) === e.target.value);
                    const media = data.media.find((item) => String(item.id) === mediaId);
                    if (media && media.finish_name !== null && media.finish_name !== next?.finish) setMediaId("");
                    setSceneError(false);
                  }}>
                    {data.variants.map((item) => <option key={item.id} value={item.id}>
                      {item.sku} ({[item.size, item.finish].filter(Boolean).join(" · ") || "—"})
                    </option>)}
                  </NativeSelect>
                </label>
                <label>
                  {vi ? "Media (tùy chọn)" : "Media (optional)"}
                  <NativeSelect value={mediaId} onChange={(e) => { setMediaId(e.target.value); setSceneError(false); }} disabled={busy || !matchingMedia.length}>
                    <option value="">{matchingMedia.length
                      ? (vi ? "Tự chọn media phù hợp" : "Auto-select matching media")
                      : (vi ? "Chưa có media phù hợp" : "No matching media")}</option>
                    {matchingMedia.map((item) => <option key={item.id} value={item.id}>
                      #{item.id} · {item.version}{item.finish_name ? ` (${item.finish_name})` : ""}
                    </option>)}
                  </NativeSelect>
                </label>
              </>}
            </div>
            {data && !matchingMedia.length && <p role="status" className="notice">
              {vi
                ? "Chưa có media phù hợp. Gửi tệp GLB và mã hàng hoặc màu xe cho người quản lý triển khai."
                : "No matching media. Send the GLB file and SKU or finish to the deployment manager."}
            </p>}
          </section>

          {dataState.refreshing && data && <p role="status">{vi ? "Đang cập nhật…" : "Updating…"}</p>}
          {dataState.error && !dataState.refreshing ? (
            <ErrorState title={vi ? "Không tải được danh sách điểm bấm." : "Could not load hotspots."}
              action={<Button variant="outline" onClick={() => setVersion((v) => v + 1)}>{vi ? "Thử lại" : "Retry"}</Button>} />
          ) : !data ? (
            <Loading locale={locale} rows={6} />
          ) : (
            <div className="hotspot-workspace">
              <div className="hotspot-directory">
                {previewGlb && <section className="admin-panel hotspot-viewer">
                  <Button type="button" variant="outline" aria-expanded={previewOpen} onClick={() => void togglePreview()}>
                    {previewOpen
                      ? (vi ? "Ẩn mô hình 3D" : "Hide 3D preview")
                      : (vi ? "Xem trước mô hình 3D" : "Preview 3D model")}
                  </Button>
                  {previewOpen && (sceneError ? (
                    <p role="alert">{vi ? "Không mở được mô hình. Dùng danh sách." : "Viewer unavailable. Use the list."}</p>
                  ) : scene ? (
                    <div className="hotspot-model">
                      <scene.ModelScene key={previewGlb} src={previewGlb} orbit={previewOrbit} fov={bikeFieldOfView} decay={reducedMotion ? 0 : 120}
                        className="model loaded" label={vi ? "Xem trước điểm bấm 3D" : "3D hotspot preview"}
                        onLoad={() => {}} onError={() => setSceneError(true)}>
                        {data.hotspots.map((spot) => spot.position && spot.variant_id === variant?.id
                          && spot.media_id === previewMedia?.id && spot.glb_path === previewGlb && (
                            <button type="button" key={spot.id} data-position={spot.position.join(" ")}
                              aria-pressed={editing?.id === spot.id} disabled={busy} onClick={() => editHotspot(spot)}>
                              {vi ? spot.vi : spot.en}
                            </button>
                          ))}
                      </scene.ModelScene>
                    </div>
                  ) : <><p>{vi ? "Đang tải mô hình…" : "Loading model…"}</p><Loading locale={locale} rows={2} /></>)}
                </section>}
                <section className="admin-panel staff-panels">
                  <h2>{vi ? `Danh sách điểm bấm (${data.hotspots.length})` : `Hotspots (${data.hotspots.length})`}</h2>
                  {deleteError && <p role="alert" className="notice">{deleteError}</p>}
                  {data.hotspots.length === 0 ? (
                    <Nothing>{vi ? "Xe này chưa có điểm bấm." : "No hotspots on this bike."}</Nothing>
                  ) : (
                    <div className="staff-panels">
                      {data.hotspots.map((spot) => (
                        <article className="hotspot-record" key={spot.id} data-hotspot-id={spot.id}>
                          <div className="catalog-card-head">
                            <div>
                              <h3>{spot.vi} / {spot.en}</h3>
                              <p className="service-table-sub">
                                {spot.variant_sku} · {interfaceLabels[spot.interface]?.[vi ? 0 : 1] ?? spot.interface}
                                {spot.dimension ? ` · ${spot.dimension}` : ""}
                              </p>
                            </div>
                            <div className="catalog-badges">
                              <span className="service-badge" data-active={spot.reviewed}>
                                {spot.reviewed ? (vi ? "Đã duyệt" : "Reviewed") : (vi ? "Nháp" : "Draft")}
                              </span>
                              {spot.revision !== spot.variant_revision && (
                                <span className="service-badge">
                                  {vi ? "Cần đồng bộ phiên bản" : "Revision mismatch"}
                                </span>
                              )}
                            </div>
                          </div>
                          {spot.position && (
                            <p className="service-table-sub">
                              {vi ? "Tọa độ 3D:" : "3D position:"} {spot.position.join(", ")} m
                            </p>
                          )}
                          {spot.skus.length > 0 && (
                            <div className="catalog-badges">
                              {spot.skus.map((sku) => <span className="service-badge" key={sku}>{sku}</span>)}
                            </div>
                          )}
                          {spot.services.length > 0 && (
                            <p className="service-table-sub">
                              {vi ? "Dịch vụ:" : "Services:"} {spot.services.map((code) => data.service_options.find((service) => service.code === code)?.[vi ? "name_vi" : "name_en"] ?? code).join(", ")}
                            </p>
                          )}
                          <div className="catalog-card-actions">
                            <Button id={`hotspot-edit-${spot.id}`} type="button" variant="outline" disabled={busy} aria-pressed={editing?.id === spot.id} onClick={() => editHotspot(spot)}>
                              {vi ? "Sửa" : "Edit"}<span className="sr-only"> {vi ? spot.vi : spot.en}</span>
                            </Button>
                            <ConfirmButton
                              locale={locale}
                              label={vi ? "Xóa" : "Delete"}
                              of={vi ? spot.vi : spot.en}
                              title={vi ? "Xóa điểm bấm này?" : "Delete this hotspot?"}
                              text={vi ? `Điểm bấm "${spot.vi}" sẽ bị xóa khỏi xe.` : `Hotspot "${spot.en}" will be removed from this bike.`}
                              disabled={busy}
                              onConfirm={() => void deleteHotspot(spot.id)}
                            />
                          </div>
                        </article>
                      ))}
                    </div>
                  )}
                </section>
              </div>
              <HotspotForm
                key={form}
                slug={selectedSlug}
                data={data}
                editing={editing}
                vi={vi}
                variantId={variantId}
                mediaId={mediaId}
                hasMatchingMedia={matchingMedia.length > 0}
                busy={busy}
                setBusy={setBusy}
                onSaved={() => { setEditing(null); setVersion((v) => v + 1); }}
                onTyped={() => { typedIn.current = form; }}
                onCancel={() => {
                  typedIn.current = "";
                  flushSync(() => setEditing(null));
                  document.getElementById(`hotspot-edit-${editing?.id}`)?.focus();
                }}
              />
            </div>
          )}
        </>
      )}
      {question}
    </div>
  );
}
