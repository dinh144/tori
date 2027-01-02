import { Fragment, useState, type FormEvent } from "react";
import type { Locale } from "./api";
import { interfaceLabels, interfaceList, type InterfaceKind } from "./admin-catalogue-fit-helpers";
import { reasons } from "./bench-data";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { NativeSelect } from "./components/ui/native-select";
import { Textarea } from "./components/ui/textarea";
import { request, useAdminData } from "./staff-request";
import { saved } from "./staff-saved";
import { ErrorState, Loading, Nothing, PageHeader, WaitButton } from "./states";
import "./admin-fit-evidence.css";

type FitEvidence = {
  id: number;
  interface: string;
  host_variant_id: number;
  host_sku: string;
  host_product_slug: string;
  host_name: string;
  host_revision: number;
  host_current_revision: number;
  host_lot: string | null;
  attachment_variant_id: number;
  attachment_sku: string;
  attachment_product_slug: string;
  attachment_name: string;
  attachment_revision: number;
  attachment_current_revision: number;
  attachment_lot: string | null;
  verdict: "fits" | "fits_by_specification" | "does_not_fit" | "unknown";
  verdict_reason: string;
  evidence: Record<string, unknown>;
  withdrawn_at: string | null;
  withdrawal_reason: string | null;
  affected_order_count: number;
};

const verdictLabels = {
  fits: ["Vừa", "Fits"],
  fits_by_specification: ["Hợp theo thông số", "Fits by spec"],
  does_not_fit: ["Không vừa", "Does not fit"],
  unknown: ["Chưa rõ", "Unknown"],
} as const;

type Source = { kind?: string; reference?: string; recorded_on?: string };
type Length = { value: string | number; unit: string };

/** What was measured and where that is written down. Evidence in a shape this page does not know stays as it was recorded. */
function Recorded({ evidence, vi }: { evidence: Record<string, unknown>; vi: boolean }) {
  const found = evidence as {
    dimensions?: { kind?: string; diameter?: Length; minimum?: Length; maximum?: Length; host_standard?: string; attachment_standard?: string };
    host_source?: Source; attachment_source?: Source; installation_source?: Source | null; curated_conflict?: string | null;
  };
  const size = found.dimensions;
  const length = (value: Length) => `${Number(value.value).toLocaleString(vi ? "vi-VN" : "en-US", { maximumFractionDigits: 4 })} ${value.unit}`;
  const measured = size?.kind === "inspected" ? (vi ? "Kiểm tra trực tiếp, không ghi số đo" : "Inspected, no figures recorded")
    : size?.kind === "clamp" && size.diameter && size.minimum && size.maximum ? (vi
      ? `Đường kính xe ${length(size.diameter)}; phụ kiện kẹp từ ${length(size.minimum)} đến ${length(size.maximum)}`
      : `Bike diameter ${length(size.diameter)}; the part clamps ${length(size.minimum)} to ${length(size.maximum)}`)
    : size?.kind === "standard" ? (vi ? `Xe: ${size.host_standard}; phụ kiện: ${size.attachment_standard}` : `Bike: ${size.host_standard}; part: ${size.attachment_standard}`)
    : null;
  if (!measured || !found.host_source || !found.attachment_source) return <pre>{JSON.stringify(evidence, null, 2)}</pre>;
  const source = (value?: Source | null) => value
    ? [value.kind === "measurement" ? (vi ? "Cửa hàng đo" : "Measured") : (vi ? "Thông số nhà cung cấp" : "Supplier specification"), value.reference,
      value.recorded_on?.split("-").reverse().join("/")].filter(Boolean).join(" · ")
    : vi ? "Chưa ghi nhận" : "Not recorded";
  const rows = [
    [vi ? "Thông số" : "Measurement", measured],
    [vi ? "Nguồn về xe" : "Bike source", source(found.host_source)],
    [vi ? "Nguồn về phụ kiện" : "Part source", source(found.attachment_source)],
    [vi ? "Nguồn về lắp thử" : "Trial fitting source", source(found.installation_source)],
    ...(found.curated_conflict ? [[vi ? "Xung đột đã ghi nhận" : "Recorded conflict", found.curated_conflict]] : []),
  ];
  return <dl>{rows.map(([name, value]) => <Fragment key={name}><dt>{name}</dt><dd>{value}</dd></Fragment>)}</dl>;
}

function Side({ title, name, sku, lot, revision, current, vi }: {
  title: string; name: string; sku: string; lot: string | null; revision: number; current: number; vi: boolean;
}) {
  return <div>
    <small>{title}</small>
    <p><strong>{name}</strong></p>
    <p>{sku}</p>
    <p>{lot ? `${vi ? "Lô" : "Lot"} ${lot} · ` : ""}{vi ? "Phiên bản" : "Revision"} {revision}{revision !== current && <strong>{vi ? ` (hiện tại là ${current})` : ` (now ${current})`}</strong>}</p>
  </div>;
}

function EvidenceRow({ row, locale, onWithdrawn }: { row: FitEvidence; locale: Locale; onWithdrawn: () => void }) {
  const vi = locale === "vi";
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [errorText, setErrorText] = useState("");
  const orders = row.affected_order_count;
  const affected = vi ? `${orders} đơn đang xử lý liên quan` : `${orders} open ${orders === 1 ? "order" : "orders"} affected`;

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const summary = event.currentTarget.closest("details")?.querySelector("summary");
    const trimmed = reason.trim();
    if (!trimmed) {
      setErrorText(vi ? "Vui lòng nhập lý do thu hồi." : "Please enter a withdrawal reason.");
      return;
    }
    setBusy(true);
    setErrorText("");
    try {
      await request<{ withdrawn_at: string }>(`/admin/fit-rules/${row.id}/withdraw`, {
        method: "POST",
        body: JSON.stringify({ reason: trimmed }),
      });
      saved(vi ? "Đã thu hồi bằng chứng tương thích." : "Fit evidence withdrawn.");
      // The form goes away with the next answer.
      summary?.focus();
      onWithdrawn();
    } catch {
      setErrorText(vi ? "Chưa thu hồi được bằng chứng. Kiểm tra lại trạng thái." : "Couldn't withdraw evidence. Check its status.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <li data-evidence-id={row.id}>
      <div className="evidence-head">
        <h2>#{row.id} · {interfaceLabels[row.interface as InterfaceKind]?.[vi ? 0 : 1] ?? row.interface}</h2>
        <span className="service-badge" data-active={!row.withdrawn_at}>
          {row.withdrawn_at ? (vi ? "Đã thu hồi" : "Withdrawn") : (vi ? "Đang hiệu lực" : "Active")}
        </span>
      </div>
      <div className="evidence-pair">
        <Side vi={vi} title={vi ? "Xe" : "Bike"} name={row.host_name} sku={row.host_sku} lot={row.host_lot} revision={row.host_revision} current={row.host_current_revision} />
        <Side vi={vi} title={vi ? "Phụ kiện / phụ tùng" : "Accessory or part"} name={row.attachment_name} sku={row.attachment_sku} lot={row.attachment_lot} revision={row.attachment_revision} current={row.attachment_current_revision} />
        <div className="evidence-verdict">
          <small>{vi ? "Kết luận" : "Verdict"}</small>
          <p><strong>{verdictLabels[row.verdict][vi ? 0 : 1]}</strong>{!row.withdrawn_at && ` (${reasons[row.verdict_reason]?.[locale] ?? row.verdict_reason})`}</p>
          <p data-affected={orders > 0}>{affected}</p>
        </div>
      </div>
      {row.withdrawn_at && <p>
        {vi ? "Thu hồi lúc" : "Withdrawn at"}:{" "}
        <time dateTime={row.withdrawn_at}>
          {new Date(row.withdrawn_at).toLocaleString(vi ? "vi-VN" : "en-US", { timeZone: "Asia/Ho_Chi_Minh", dateStyle: "medium", timeStyle: "short" })}
        </time>
        {row.withdrawal_reason ? ` · ${row.withdrawal_reason}` : ""}
      </p>}
      <details>
        <summary>{vi ? "Xem bằng chứng" : "Inspect evidence"}<span className="sr-only"> #{row.id}</span></summary>
        <div className="evidence-open">
          <Recorded evidence={row.evidence} vi={vi} />
          {!row.withdrawn_at && <form onSubmit={(event) => void submit(event)} noValidate>
            <h3>{vi ? "Thu hồi bằng chứng" : "Withdraw evidence"}</h3>
            <p className={orders > 0 ? "notice" : undefined}>{affected}. {vi
              ? "Thu hồi sẽ đánh dấu các lịch hẹn liên quan để cửa hàng xử lý."
              : "Withdrawing flags linked bookings for the store to handle and closes pending orders."}</p>
            <label>
              {vi ? "Lý do thu hồi" : "Withdrawal reason"}
              <Textarea value={reason} required maxLength={1000} disabled={busy}
                placeholder={vi ? "Nêu rõ lý do kỹ thuật hoặc sai sót lô hàng..." : "State the technical issue or lot discrepancy..."}
                onChange={(event) => setReason(event.target.value)} />
            </label>
            {errorText && <p role="alert" className="notice">{errorText}</p>}
            <WaitButton type="submit" variant="destructive" busy={busy}>{vi ? "Xác nhận thu hồi" : "Confirm withdrawal"}</WaitButton>
          </form>}
        </div>
      </details>
    </li>
  );
}

const pageSize = 50;

function EvidencePage({ locale, filters, offset, version, onChanged, onMore }: {
  locale: Locale;
  filters: string;
  offset: number;
  version: number;
  onChanged: () => void;
  onMore?: () => void;
}) {
  const vi = locale === "vi";
  // One row over the page says whether there is more.
  const state = useAdminData<FitEvidence[]>(`/admin/fit-rules?${filters}&limit=${pageSize + 1}&offset=${offset}&v=${version}`);

  if (state.error) return <ErrorState title={vi ? "Không tải được bằng chứng." : "Could not load the evidence."}
    action={<Button loading={state.refreshing} onClick={onChanged}>{vi ? "Thử lại" : "Retry"}</Button>} />;
  if (!state.data) return <Loading locale={locale} rows={6} />;
  if (state.data.length === 0 && !offset) return <Nothing next={vi ? "Đổi từ khóa hoặc bộ lọc rồi tìm lại." : "Change the search or the filters."}>{vi ? "Không có bằng chứng phù hợp." : "No matching evidence."}</Nothing>;
  return <>
    <ul className="evidence-list">
      {state.data.slice(0, pageSize).map((row) => <EvidenceRow key={row.id} row={row} locale={locale} onWithdrawn={onChanged} />)}
    </ul>
    {onMore && state.data.length > pageSize && (
      <Button type="button" variant="outline" onClick={onMore}>{vi ? "Xem thêm" : "Show more"}</Button>
    )}
  </>;
}

function EvidenceList({ locale, filters }: { locale: Locale; filters: string }) {
  const [pages, setPages] = useState(1);
  // A withdrawal moves its row to the end, so every open page is asked for again.
  const [version, setVersion] = useState(0);
  return (
    <div className="evidence-pages">
      {Array.from({ length: pages }, (_, page) => (
        <EvidencePage key={page} locale={locale} filters={filters} offset={page * pageSize} version={version}
          onChanged={() => setVersion((v) => v + 1)} onMore={page === pages - 1 ? () => setPages(pages + 1) : undefined} />
      ))}
    </div>
  );
}

export function AdminFitEvidence({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState<"all" | "active" | "withdrawn">("all");
  const [iface, setIface] = useState("");

  const filters = new URLSearchParams({
    locale,
    status,
    ...(iface ? { interface: iface } : {}),
    ...(search.trim() ? { search: search.trim() } : {}),
  }).toString();

  return (
    <div className="evidence-page">
      <PageHeader title={vi ? "Bằng chứng tương thích phụ kiện" : "Accessory fit evidence"} />
      <div className="admin-panel evidence-filter">
        <label>
          {vi ? "Tìm SKU, slug hoặc lô hàng" : "Search SKU, slug, or lot"}
          <Input
            type="search"
            value={search}
            maxLength={180}
            onChange={(e) => setSearch(e.target.value)}
          />
        </label>
        <label>
          {vi ? "Trạng thái" : "Status"}
          <NativeSelect value={status} onChange={(e) => setStatus(e.target.value as "all" | "active" | "withdrawn")}>
            <option value="all">{vi ? "Tất cả" : "All"}</option>
            <option value="active">{vi ? "Đang hiệu lực" : "Active"}</option>
            <option value="withdrawn">{vi ? "Đã thu hồi" : "Withdrawn"}</option>
          </NativeSelect>
        </label>
        <label>
          {vi ? "Vị trí lắp đặt" : "Interface"}
          <NativeSelect value={iface} onChange={(e) => setIface(e.target.value)}>
            <option value="">{vi ? "Tất cả" : "All"}</option>
            {interfaceList.map((key) => (
              <option key={key} value={key}>{interfaceLabels[key][vi ? 0 : 1]}</option>
            ))}
          </NativeSelect>
        </label>
      </div>

      <details className="evidence-help">
        <summary>{vi ? "Cách thêm bằng chứng" : "How to add evidence"}</summary>
        <p>{vi
          ? "Để thêm bằng chứng, gửi kết quả kiểm tra lắp ráp, mã hàng và lô phụ kiện cho người quản lý triển khai để họ ghi nhận."
          : "To add evidence, send the workshop fit check, SKU and accessory lot to the deployment maintainer for registration."}</p>
      </details>

      <EvidenceList key={filters} locale={locale} filters={filters} />
    </div>
  );
}
