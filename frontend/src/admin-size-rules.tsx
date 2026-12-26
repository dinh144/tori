import { useEffect, useState, type FormEvent } from "react";
import { useSearchParams } from "react-router";
import type { Locale } from "./api";
import {
  validateSizeRuleDrafts,
  type SizeRuleDraft,
  type SizeRulePayload,
} from "./admin-catalogue-fit-helpers";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { NativeSelect } from "./components/ui/native-select";
import { request, RequestError, useAdminData } from "./staff-request";
import { saved } from "./staff-saved";
import { Loading, Nothing, WaitButton } from "./states";

export type BikeSummary = {
  slug: string;
  name_vi: string;
  name_en: string;
  category: string;
  lifecycle: string;
  variant_sizes: string[];
  rule_count: number;
};

type BikeSizeRulesResponse = {
  slug: string;
  name_vi: string;
  name_en: string;
  variant_sizes: string[];
  rules: SizeRulePayload[];
};

const todayIso = () => new Date().toISOString().slice(0, 10);

function defaultMeta() {
  return {
    source_url: "",
    chart_version: "v1",
    region: "VN",
    model_year: String(new Date().getFullYear()),
    verified_on: todayIso(),
  };
}

function toDrafts(rules: SizeRulePayload[]): SizeRuleDraft[] {
  return rules.map((item) => ({
    size: item.size,
    min_cm: String(item.min_cm),
    max_cm: String(item.max_cm),
    source_url: item.source_url,
    chart_version: item.chart_version,
    region: item.region,
    model_year: String(item.model_year),
    verified_on: item.verified_on,
  }));
}

function mapServerError(error: RequestError, vi: boolean): string {
  const detail = error.detail;
  switch (error.code) {
    case "size_range_overlap":
      return vi
        ? `Khoảng cỡ bị chồng chéo giữa ${String(detail?.first_size ?? "")} và ${String(detail?.second_size ?? "")}.`
        : `Size range overlap between ${String(detail?.first_size ?? "")} and ${String(detail?.second_size ?? "")}.`;
    case "size_range_gap":
      return vi
        ? `Khoảng cỡ bị hở giữa ${String(detail?.first_size ?? "")} (${String(detail?.gap_from_cm ?? "")} cm) và ${String(detail?.second_size ?? "")} (${String(detail?.gap_to_cm ?? "")} cm).`
        : `Size range gap between ${String(detail?.first_size ?? "")} (${String(detail?.gap_from_cm ?? "")} cm) and ${String(detail?.second_size ?? "")} (${String(detail?.gap_to_cm ?? "")} cm).`;
    case "duplicate_size":
      return vi
        ? `Cỡ ${String(detail?.size ?? "")} bị trùng lặp.`
        : `Size ${String(detail?.size ?? "")} is duplicated.`;
    case "invalid_size_bounds":
      return vi
        ? `Khoảng chiều cao của cỡ ${String(detail?.size ?? "")} không hợp lệ.`
        : `Invalid height bounds for size ${String(detail?.size ?? "")}.`;
    case "invalid_source_url":
      return vi
        ? `URL nguồn của cỡ ${String(detail?.size ?? "")} không hợp lệ.`
        : `Invalid source URL for size ${String(detail?.size ?? "")}.`;
    case "unknown_bike_size":
      return vi
        ? `Cỡ ${String(detail?.size ?? "")} không tồn tại trên các phiên bản hiện có của xe.`
        : `Size ${String(detail?.size ?? "")} does not exist on this bike's variants.`;
    default:
      return vi ? "Không thể lưu bảng chọn cỡ." : "Could not save size rules.";
  }
}

export function AdminSizeRules({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const [params, setParams] = useSearchParams();
  const bikesState = useAdminData<BikeSummary[]>("/admin/size-rules");
  const requestedSlug = params.get("bike") ?? "";
  const selectedSlug = bikesState.data?.some((b) => b.slug === requestedSlug)
    ? requestedSlug
    : bikesState.data?.[0]?.slug ?? "";

  const rulesState = useAdminData<BikeSizeRulesResponse>(
    selectedSlug ? `/admin/bikes/${encodeURIComponent(selectedSlug)}/size-rules` : null,
  );
  const [drafts, setDrafts] = useState<SizeRuleDraft[]>([]);
  const [loadedKey, setLoadedKey] = useState("");
  const [meta, setMeta] = useState(defaultMeta);
  const [busy, setBusy] = useState(false);
  const [errorText, setErrorText] = useState("");

  useEffect(() => {
    if (!rulesState.data) return;
    const key = `${rulesState.data.slug}:${JSON.stringify(rulesState.data.rules)}`;
    if (key === loadedKey) return;
    setLoadedKey(key);
    const next = toDrafts(rulesState.data.rules);
    setDrafts(next);
    setErrorText("");
    if (rulesState.data.rules.length > 0) {
      const first = rulesState.data.rules[0];
      setMeta({
        source_url: first.source_url,
        chart_version: first.chart_version,
        region: first.region,
        model_year: String(first.model_year),
        verified_on: first.verified_on,
      });
    } else {
      setMeta(defaultMeta());
    }
  }, [rulesState.data, loadedKey]);

  const variantSizes = rulesState.data?.variant_sizes ?? [];
  const validation = validateSizeRuleDrafts(drafts, vi, rulesState.data?.variant_sizes);

  function addRow(sizeName?: string) {
    const used = new Set(drafts.map((row) => row.size.trim().toLowerCase()));
    const nextSize = sizeName ?? variantSizes.find((size) => !used.has(size.toLowerCase())) ?? variantSizes[0] ?? "";
    const lastMax = drafts.at(-1)?.max_cm.trim();
    const min = lastMax && Number.isFinite(Number(lastMax)) ? lastMax : "160";
    const max = String(Math.min(250, Number(min) + 10));
    setDrafts((current) => [
      ...current,
      { size: nextSize, min_cm: min, max_cm: max, ...meta },
    ]);
    setErrorText("");
  }

  function addFromVariants() {
    if (!rulesState.data) return;
    const existing = new Set(drafts.map((row) => row.size.trim().toLowerCase()));
    const missing = rulesState.data.variant_sizes.filter((size) => !existing.has(size.toLowerCase()));
    if (!missing.length) return;
    let cursor = Number(drafts.at(-1)?.max_cm);
    if (!Number.isFinite(cursor) || cursor < 50 || cursor >= 240) cursor = 160;
    const added = missing.map((size) => {
      const min = cursor;
      const max = Math.min(250, min + 10);
      cursor = max;
      return { size, min_cm: String(min), max_cm: String(max), ...meta };
    });
    setDrafts((current) => [...current, ...added]);
    setErrorText("");
  }

  function updateRow(index: number, patch: Partial<SizeRuleDraft>) {
    setDrafts((current) => current.map((row, idx) => (idx === index ? { ...row, ...patch } : row)));
    setErrorText("");
  }

  function applyMetaToAll() {
    setDrafts((current) => current.map((row) => ({ ...row, ...meta })));
  }

  async function handleSave(event: FormEvent) {
    event.preventDefault();
    if (!selectedSlug || busy) return;
    const check = validateSizeRuleDrafts(drafts, vi, rulesState.data?.variant_sizes);
    if (!check.ok) {
      setErrorText(check.message);
      return;
    }
    setBusy(true);
    setErrorText("");
    try {
      const updated = await request<BikeSizeRulesResponse>(
        `/admin/bikes/${encodeURIComponent(selectedSlug)}/size-rules`,
        { method: "PUT", body: JSON.stringify({ rules: check.sorted }) },
      );
      rulesState.setData(updated);
      setDrafts(toDrafts(updated.rules));
      saved(vi ? "Đã lưu bảng chọn cỡ." : "Size rules saved.");
    } catch (failure) {
      setErrorText(
        failure instanceof RequestError
          ? mapServerError(failure, vi)
          : (vi ? "Không thể lưu bảng chọn cỡ." : "Could not save size rules."),
      );
    } finally {
      setBusy(false);
    }
  }

  const minAll = validation.ok && validation.sorted.length
    ? validation.sorted[0].min_cm
    : 150;
  const maxAll = validation.ok && validation.sorted.length
    ? validation.sorted[validation.sorted.length - 1].max_cm
    : 200;
  const spanAll = Math.max(1, maxAll - minAll);

  return (
    <div className="staff-panels">
      <h1>{vi ? "Quy tắc chọn cỡ xe" : "Bike size rules"}</h1>
      <p>
        {vi
          ? "Các khoảng chiều cao phải nối liền nhau (không chồng chéo, không để hở). Thay đổi chỉ cập nhật bảng gợi ý chọn cỡ và không ảnh hưởng dữ liệu sản phẩm hay đơn hàng cũ."
          : "Height ranges must be contiguous with no overlap or gaps. Saving only updates the fit chart and never modifies variants or past orders."}
      </p>

      {bikesState.error ? (
        <p role="alert">{vi ? "Không tải được danh sách xe." : "Could not load bikes."}</p>
      ) : !bikesState.data ? (
        <Loading locale={locale} rows={4} />
      ) : bikesState.data.length === 0 ? (
        <Nothing>{vi ? "Chưa có xe đạp nào trong danh mục." : "No bikes in catalogue yet."}</Nothing>
      ) : (
        <>
          <div className="admin-panel">
            <label>
              {vi ? "Chọn mẫu xe" : "Select bike"}
              <NativeSelect
                value={selectedSlug}
                onChange={(e) => {
                  setParams({ bike: e.target.value }, { replace: true });
                  setLoadedKey("");
                  setErrorText("");
                }}
              >
                {bikesState.data.map((bike) => (
                  <option key={bike.slug} value={bike.slug}>
                    {vi ? bike.name_vi : bike.name_en} ({bike.rule_count} {vi ? "cỡ" : "rules"})
                  </option>
                ))}
              </NativeSelect>
            </label>
            {rulesState.data && (
              <div className="catalog-badges">
                <span className="service-table-sub">
                  {vi ? "Các cỡ đang có trên phiên bản xe:" : "Existing variant sizes:"}
                </span>
                {rulesState.data.variant_sizes.length > 0 ? (
                  rulesState.data.variant_sizes.map((size) => (
                    <span className="service-badge" key={size}>{size}</span>
                  ))
                ) : (
                  <span className="service-table-sub">{vi ? "Chưa có cỡ." : "None."}</span>
                )}
              </div>
            )}
          </div>

          {rulesState.error ? (
            <p role="alert">{vi ? "Không tải được bảng chọn cỡ của xe." : "Could not load size rules."}</p>
          ) : !rulesState.data ? (
            <Loading locale={locale} rows={4} />
          ) : (
            <form className="admin-panel staff-panels" onSubmit={(e) => void handleSave(e)} noValidate>
              <div>
                <h2>{vi ? "Nguồn tham khảo mặc định" : "Chart metadata"}</h2>
                <div className="catalog-form-grid">
                  <label>
                    {vi ? "URL nguồn" : "Source URL"}
                    <Input
                      type="url"
                      value={meta.source_url}
                      onChange={(e) => setMeta((m) => ({ ...m, source_url: e.target.value }))}
                    />
                  </label>
                  <label>
                    {vi ? "Phiên bản bảng" : "Chart version"}
                    <Input
                      value={meta.chart_version}
                      maxLength={80}
                      onChange={(e) => setMeta((m) => ({ ...m, chart_version: e.target.value }))}
                    />
                  </label>
                  <label>
                    {vi ? "Khu vực" : "Region"}
                    <Input
                      value={meta.region}
                      maxLength={40}
                      onChange={(e) => setMeta((m) => ({ ...m, region: e.target.value }))}
                    />
                  </label>
                  <label>
                    {vi ? "Năm mẫu" : "Model year"}
                    <Input
                      type="number"
                      min={1990}
                      max={2100}
                      value={meta.model_year}
                      onChange={(e) => setMeta((m) => ({ ...m, model_year: e.target.value }))}
                    />
                  </label>
                  <label>
                    {vi ? "Ngày xác minh" : "Verified on"}
                    <Input
                      type="date"
                      value={meta.verified_on}
                      onChange={(e) => setMeta((m) => ({ ...m, verified_on: e.target.value }))}
                    />
                  </label>
                </div>
                <Button type="button" variant="outline" disabled={busy || drafts.length === 0} onClick={applyMetaToAll}>
                  {vi ? "Áp dụng nguồn này cho mọi dòng" : "Apply metadata to all rows"}
                </Button>
              </div>

              {validation.ok && validation.sorted.length > 0 && (
                <div className="size-bar-wrap" aria-label={vi ? "Biểu đồ nối tiếp cỡ xe" : "Size continuity bar"}>
                  <div className="size-bar">
                    {validation.sorted.map((item) => (
                      <div
                        key={item.size}
                        className="size-bar-seg"
                        style={{ flexGrow: Math.max(0.01, (item.max_cm - item.min_cm) / spanAll) }}
                      >
                        <strong>{item.size}</strong>
                        <span>{item.min_cm}–{item.max_cm}</span>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              <div className="size-rules-list">
                {drafts.map((row, index) => (
                  <div className="size-rule-row" key={index} data-size-rule-row={index}>
                    <label>
                      {vi ? "Cỡ" : "Size"}
                      {variantSizes.length > 0 ? (
                        <NativeSelect
                          value={row.size}
                          onChange={(e) => updateRow(index, { size: e.target.value })}
                        >
                          {!row.size && <option value="">{vi ? "Chọn cỡ" : "Select size"}</option>}
                          {row.size && !variantSizes.some((size) => size.toLowerCase() === row.size.trim().toLowerCase()) && (
                            <option value={row.size}>{row.size}</option>
                          )}
                          {variantSizes.map((size) => (
                            <option key={size} value={size}>{size}</option>
                          ))}
                        </NativeSelect>
                      ) : (
                        <Input
                          value={row.size}
                          maxLength={40}
                          placeholder="S"
                          onChange={(e) => updateRow(index, { size: e.target.value })}
                        />
                      )}
                    </label>
                    <label>
                      {vi ? "Từ (cm)" : "Min (cm)"}
                      <Input
                        type="number"
                        step="any"
                        min={50}
                        max={250}
                        value={row.min_cm}
                        onChange={(e) => updateRow(index, { min_cm: e.target.value })}
                      />
                    </label>
                    <label>
                      {vi ? "Đến (cm)" : "Max (cm)"}
                      <Input
                        type="number"
                        step="any"
                        min={50}
                        max={250}
                        value={row.max_cm}
                        onChange={(e) => updateRow(index, { max_cm: e.target.value })}
                      />
                    </label>
                    <Button
                      type="button"
                      variant="outline"
                      disabled={busy}
                      aria-label={vi ? `Xóa dòng ${row.size || index + 1}` : `Remove row ${row.size || index + 1}`}
                      onClick={() => setDrafts((current) => current.filter((_, idx) => idx !== index))}
                    >
                      {vi ? "Xóa dòng" : "Remove"}
                    </Button>
                  </div>
                ))}
                {drafts.length === 0 && (
                  <p className="service-table-sub">
                    {vi
                      ? "Chưa có dòng nào. Thêm từng cỡ hoặc tạo nhanh từ cỡ phiên bản."
                      : "No size rows yet. Add sizes manually or import from variant sizes."}
                  </p>
                )}
              </div>

              {!validation.ok && !errorText && (
                <p role="alert" className="notice">{validation.message}</p>
              )}
              {errorText && (
                <p role="alert" className="notice">{errorText}</p>
              )}

              <div className="catalog-card-actions">
                <Button type="button" variant="outline" disabled={busy || variantSizes.length === 0} onClick={() => addRow()}>
                  {vi ? "Thêm cỡ" : "Add size"}
                </Button>
                {variantSizes.length > 0 && (
                  <Button type="button" variant="outline" disabled={busy} onClick={addFromVariants}>
                    {vi ? "Lấy từ cỡ phiên bản" : "Add variant sizes"}
                  </Button>
                )}
                <WaitButton type="submit" busy={busy} disabled={!validation.ok}>
                  {vi ? "Lưu bảng chọn cỡ" : "Save size rules"}
                </WaitButton>
              </div>
            </form>
          )}
        </>
      )}
    </div>
  );
}
