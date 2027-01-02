import { useEffect, useId, useState, type FormEvent } from "react";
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
import { ErrorState, Loading, Nothing, PageHeader, WaitButton } from "./states";
import { sortSizes } from "./variant-choices";
import "./admin-size-rules.css";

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

function defaultMeta() {
  return {
    source_url: "",
    chart_version: "v1",
    region: "VN",
    model_year: String(new Date().getFullYear()),
    // The day somebody read the chart: a person types it.
    verified_on: "",
  };
}

const metaKeys = ["source_url", "chart_version", "region", "model_year", "verified_on"] as const;

/** The source of one row in a line; the address in short. */
function sourceLine(row: SizeRuleDraft, vi: boolean): string {
  if (!row.source_url.trim()) return vi ? "Chưa có nguồn" : "No source yet";
  const host = URL.canParse(row.source_url) ? new URL(row.source_url).hostname : row.source_url;
  return [host, row.chart_version, row.region, row.model_year, row.verified_on].filter(Boolean).join(" · ");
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
  const [version, setVersion] = useState(0);
  const problem = useId();
  const bikesState = useAdminData<BikeSummary[]>(`/admin/size-rules?v=${version}`);
  const requestedSlug = params.get("bike") ?? "";
  const selectedSlug = bikesState.data?.some((b) => b.slug === requestedSlug)
    ? requestedSlug
    : bikesState.data?.[0]?.slug ?? "";

  const rulesState = useAdminData<BikeSizeRulesResponse>(
    selectedSlug ? `/admin/bikes/${encodeURIComponent(selectedSlug)}/size-rules?v=${version}` : null,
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

  const variantSizes = sortSizes(rulesState.data?.variant_sizes ?? []);
  const validation = validateSizeRuleDrafts(drafts, vi, rulesState.data?.variant_sizes);

  function addRow(sizeName?: string) {
    const used = new Set(drafts.map((row) => row.size.trim().toLowerCase()));
    const nextSize = sizeName ?? variantSizes.find((size) => !used.has(size.toLowerCase())) ?? variantSizes[0] ?? "";
    setDrafts((current) => [
      ...current,
      { size: nextSize, min_cm: "", max_cm: "", ...meta },
    ]);
    setErrorText("");
  }

  function addFromVariants() {
    if (!rulesState.data) return;
    const existing = new Set(drafts.map((row) => row.size.trim().toLowerCase()));
    // The heights are facts of the maker's chart: a person types them.
    const added = variantSizes.filter((size) => !existing.has(size.toLowerCase()))
      .map((size) => ({ size, min_cm: "", max_cm: "", ...meta }));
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

  const spans = validation.ok ? validation.sorted : [];
  const marked = new Set(validation.ok ? [] : validation.sizes?.map((size) => size.toLowerCase()));
  const message = errorText || (validation.ok ? "" : validation.message);
  const overwritten = drafts.filter((row) => metaKeys.some((key) => row[key] !== meta[key])).length;
  const ruled = new Set(rulesState.data?.rules.map((rule) => rule.size.toLowerCase()));
  const retry = (state: { refreshing: boolean }) => <Button loading={state.refreshing} onClick={() => setVersion((current) => current + 1)}>{vi ? "Thử lại" : "Retry"}</Button>;
  const metaField = (key: typeof metaKeys[number]) => ({
    value: meta[key],
    onChange: (event: { target: { value: string } }) => setMeta((current) => ({ ...current, [key]: event.target.value })),
  });
  const addButtons = variantSizes.length > 0 && <div className="size-actions">
    <Button type="button" variant="outline" disabled={busy} onClick={addFromVariants}>{vi ? "Lấy từ cỡ phiên bản" : "Add variant sizes"}</Button>
    <Button type="button" variant="outline" disabled={busy} onClick={() => addRow()}>{vi ? "Thêm cỡ" : "Add size"}</Button>
  </div>;

  return (
    <div className="size-page">
      <PageHeader title={vi ? "Quy tắc chọn cỡ xe" : "Bike size rules"}
        description={vi ? "Chiều cao người đi cho từng cỡ. Các khoảng phải nối liền nhau." : "Rider height for each size. The ranges must meet."} />

      {bikesState.error ? (
        <ErrorState title={vi ? "Không tải được danh sách xe." : "Could not load bikes."} action={retry(bikesState)} />
      ) : !bikesState.data ? (
        <Loading locale={locale} rows={4} />
      ) : bikesState.data.length === 0 ? (
        <Nothing>{vi ? "Chưa có xe đạp nào trong danh mục." : "No bikes in catalogue yet."}</Nothing>
      ) : (
        <>
          <section className="admin-panel size-scope">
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
                    {vi ? bike.name_vi : bike.name_en} ({bike.rule_count} {vi ? "quy tắc" : bike.rule_count === 1 ? "rule" : "rules"})
                  </option>
                ))}
              </NativeSelect>
            </label>
            {rulesState.data && <div>
              <h2>{vi ? "Cỡ của các phiên bản" : "Variant sizes"}</h2>
              {variantSizes.length > 0
                ? <ul className="size-status">{variantSizes.map((size) => <li key={size}>
                  <strong>{size}</strong> {ruled.has(size.toLowerCase()) ? (vi ? "Đã có quy tắc" : "Has a rule") : (vi ? "Chưa có quy tắc" : "No rule yet")}
                </li>)}</ul>
                : <p>{vi ? "Chưa có phiên bản nào có cỡ. Thêm cỡ ở trang sản phẩm trước." : "No variant has a size. Add sizes on the product page first."}</p>}
            </div>}
            {spans.length > 0 && (
              <div className="size-bar-wrap" role="region" tabIndex={0} aria-label={vi ? "Biểu đồ nối tiếp cỡ xe" : "Size continuity bar"}>
                <div className="size-bar">
                  {spans.map((item) => (
                    <div key={item.size} className="size-bar-seg" style={{ flexGrow: item.max_cm - item.min_cm }}>
                      <strong>{item.size}</strong>
                      <span>{item.min_cm}–{item.max_cm} cm</span>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </section>

          {rulesState.error ? (
            <ErrorState title={vi ? "Không tải được bảng chọn cỡ của xe." : "Could not load size rules."} action={retry(rulesState)} />
          ) : !rulesState.data ? (
            <Loading locale={locale} rows={4} />
          ) : (
            <form className="size-form" onSubmit={(e) => void handleSave(e)} noValidate>
              <section className="admin-panel size-ranges">
                <h2>{vi ? "Khoảng chiều cao" : "Height ranges"}</h2>
                {drafts.length === 0 ? (
                  <Nothing next={addButtons || undefined}>{vi ? "Chưa có quy tắc cho xe này." : "No rules for this bike."}</Nothing>
                ) : <>
                  {drafts.map((row, index) => {
                    const wrong = marked.has(row.size.trim().toLowerCase()) ? { "aria-invalid": true, "aria-describedby": problem } : {};
                    return (
                      <div className="size-row" key={index} data-size-rule-row={index}>
                        <label>
                          {vi ? "Cỡ" : "Size"}
                          {variantSizes.length > 0 ? (
                            <NativeSelect value={row.size} onChange={(e) => updateRow(index, { size: e.target.value })}>
                              {!row.size && <option value="">{vi ? "Chọn cỡ" : "Select size"}</option>}
                              {row.size && !variantSizes.some((size) => size.toLowerCase() === row.size.trim().toLowerCase()) && (
                                <option value={row.size}>{row.size}</option>
                              )}
                              {variantSizes.map((size) => (
                                <option key={size} value={size}>{size}</option>
                              ))}
                            </NativeSelect>
                          ) : (
                            <Input value={row.size} maxLength={40} placeholder="S" onChange={(e) => updateRow(index, { size: e.target.value })} />
                          )}
                        </label>
                        <label>
                          {vi ? "Từ (cm)" : "Min (cm)"}
                          <Input type="number" step="any" min={50} max={250} value={row.min_cm} {...wrong} onChange={(e) => updateRow(index, { min_cm: e.target.value })} />
                        </label>
                        <label>
                          {vi ? "Đến (cm)" : "Max (cm)"}
                          <Input type="number" step="any" min={50} max={250} value={row.max_cm} {...wrong} onChange={(e) => updateRow(index, { max_cm: e.target.value })} />
                        </label>
                        <p>{vi ? "Nguồn: " : "Source: "}{sourceLine(row, vi)}</p>
                        <Button
                          type="button"
                          variant="ghost"
                          disabled={busy}
                          aria-label={vi ? `Xóa dòng ${row.size || index + 1}` : `Remove row ${row.size || index + 1}`}
                          onClick={() => setDrafts((current) => current.filter((_, idx) => idx !== index))}
                        >
                          {vi ? "Xóa dòng" : "Remove"}
                        </Button>
                      </div>
                    );
                  })}
                  {addButtons}
                </>}
              </section>

              <section className="admin-panel size-source">
                <h2>{vi ? "Nguồn cho dòng mới" : "Source for new rows"}</h2>
                <label>{vi ? "URL nguồn" : "Source URL"}<Input type="url" {...metaField("source_url")} /></label>
                <div className="size-source-pair">
                  <label>{vi ? "Phiên bản bảng" : "Chart version"}<Input maxLength={80} {...metaField("chart_version")} /></label>
                  <label>{vi ? "Khu vực" : "Region"}<Input maxLength={40} {...metaField("region")} /></label>
                  <label>{vi ? "Năm mẫu" : "Model year"}<Input type="number" min={1990} max={2100} {...metaField("model_year")} /></label>
                  <label>{vi ? "Ngày xác minh" : "Verified on"}<Input type="date" {...metaField("verified_on")} /></label>
                </div>
                {drafts.length > 0 && <>
                  <p>{overwritten
                    ? (vi ? `${overwritten} dòng đang có nguồn khác và sẽ bị thay.` : `${overwritten} ${overwritten === 1 ? "row has" : "rows have"} another source, which this replaces.`)
                    : (vi ? "Mọi dòng đang dùng nguồn này." : "Every row uses this source.")}</p>
                  <Button type="button" variant="outline" disabled={busy || !overwritten} onClick={applyMetaToAll}>
                    {vi ? "Áp dụng nguồn này cho mọi dòng" : "Apply metadata to all rows"}
                  </Button>
                </>}
              </section>

              <div className="size-save">
                {message && <p id={problem} role="alert" className="notice">{message}</p>}
                <WaitButton type="submit" busy={busy} disabled={!validation.ok}>
                  {vi ? "Lưu bảng chọn cỡ" : "Save size rules"}
                </WaitButton>
                <p>{vi ? "Chỉ cập nhật gợi ý chọn cỡ. Sản phẩm và đơn hàng cũ không đổi." : "Only the size advice changes. Products and past orders stay the same."}</p>
              </div>
            </form>
          )}
        </>
      )}
    </div>
  );
}
