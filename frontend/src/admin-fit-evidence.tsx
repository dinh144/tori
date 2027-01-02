import { useState, type FormEvent } from "react";
import type { Locale } from "./api";
import { interfaceLabels, interfaceList, type InterfaceKind } from "./admin-catalogue-fit-helpers";
import { reasons } from "./bench-data";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { NativeSelect } from "./components/ui/native-select";
import { Textarea } from "./components/ui/textarea";
import { request, useAdminData } from "./staff-request";
import { saved } from "./staff-saved";
import { Loading, Nothing, WaitButton } from "./states";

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

function EvidenceCard({
  row,
  locale,
  onWithdrawn,
}: {
  row: FitEvidence;
  locale: Locale;
  onWithdrawn: () => void;
}) {
  const vi = locale === "vi";
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [errorText, setErrorText] = useState("");
  const staleHost = row.host_revision !== row.host_current_revision;
  const staleAttachment = row.attachment_revision !== row.attachment_current_revision;
  const ifaceLabel = interfaceLabels[row.interface as InterfaceKind]?.[vi ? 0 : 1] ?? row.interface;

  async function submit(event: FormEvent) {
    event.preventDefault();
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
      setOpen(false);
      setReason("");
      onWithdrawn();
    } catch {
      setErrorText(vi ? "Không thể thu hồi bằng chứng." : "Could not withdraw fit evidence.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <article className="admin-panel wrap-anywhere" data-evidence-id={row.id}>
      <div className="catalog-card-head">
        <div>
          <h2>#{row.id} · {ifaceLabel}</h2>
          <p className="service-table-sub">
            {verdictLabels[row.verdict][vi ? 0 : 1]} ({reasons[row.verdict_reason]?.[locale] ?? row.verdict_reason})
          </p>
        </div>
        <div className="catalog-badges">
          <span className="service-badge" data-active={!row.withdrawn_at}>
            {row.withdrawn_at ? (vi ? "Đã thu hồi" : "Withdrawn") : (vi ? "Đang hiệu lực" : "Active")}
          </span>
          <span className="service-badge">
            {row.affected_order_count} {vi ? "đơn liên quan" : row.affected_order_count === 1 ? "order" : "orders"}
          </span>
        </div>
      </div>

      <div className="catalog-form-grid">
        <div>
          <strong>{vi ? "Xe (chính)" : "Host bike"}</strong>
          <p>{row.host_name}</p>
          <p className="service-table-sub">
            {row.host_sku} · {vi ? "Lô" : "Lot"}: {row.host_lot ?? "—"} · v{row.host_revision}
            {staleHost && (vi ? ` (hiện tại v${row.host_current_revision})` : ` (current v${row.host_current_revision})`)}
          </p>
        </div>
        <div>
          <strong>{vi ? "Phụ kiện / phụ tùng" : "Attachment"}</strong>
          <p>{row.attachment_name}</p>
          <p className="service-table-sub">
            {row.attachment_sku} · {vi ? "Lô" : "Lot"}: {row.attachment_lot ?? "—"} · v{row.attachment_revision}
            {staleAttachment && (vi ? ` (hiện tại v${row.attachment_current_revision})` : ` (current v${row.attachment_current_revision})`)}
          </p>
        </div>
      </div>

      {row.withdrawn_at && (
        <p className="service-table-sub">
          {vi ? "Thu hồi lúc" : "Withdrawn at"}:{" "}
          <time dateTime={row.withdrawn_at}>
            {new Date(row.withdrawn_at).toLocaleString(vi ? "vi-VN" : "en-US", {
              timeZone: "Asia/Ho_Chi_Minh",
              dateStyle: "medium",
              timeStyle: "short",
            })}
          </time>
          {row.withdrawal_reason ? ` · ${row.withdrawal_reason}` : ""}
        </p>
      )}

      <details className="evidence-details">
        <summary>{vi ? "Chi tiết nguồn đo & thông số" : "Sources & measurement details"}</summary>
        <pre>{JSON.stringify(row.evidence, null, 2)}</pre>
      </details>

      {!row.withdrawn_at && (
        open ? (
          <form className="staff-panels" onSubmit={(e) => void submit(e)} noValidate>
            {row.affected_order_count > 0 && (
              <p className="notice">
                {vi
                  ? `Cảnh báo: có ${row.affected_order_count} đơn đang xử lý/đã giữ liên quan đến bằng chứng này.`
                  : `Warning: ${row.affected_order_count} open ${row.affected_order_count === 1 ? "order uses" : "orders use"} this evidence.`}
              </p>
            )}
            <label>
              {vi ? "Lý do thu hồi" : "Withdrawal reason"}
              <Textarea
                value={reason}
                required
                maxLength={1000}
                placeholder={vi ? "Nêu rõ lý do kỹ thuật hoặc sai sót lô hàng..." : "State the technical issue or lot discrepancy..."}
                onChange={(e) => setReason(e.target.value)}
              />
            </label>
            {errorText && <p role="alert" className="notice">{errorText}</p>}
            <div className="catalog-card-actions">
              <WaitButton type="submit" busy={busy}>
                {vi ? "Xác nhận thu hồi" : "Confirm withdrawal"}
              </WaitButton>
              <Button type="button" variant="outline" disabled={busy} onClick={() => { setOpen(false); setErrorText(""); }}>
                {vi ? "Hủy" : "Cancel"}
              </Button>
            </div>
          </form>
        ) : (
          <div className="catalog-card-actions">
            <Button type="button" variant="outline" onClick={() => setOpen(true)}>
              {vi ? "Thu hồi bằng chứng" : "Withdraw evidence"}<span className="sr-only"> #{row.id}</span>
            </Button>
          </div>
        )
      )}
    </article>
  );
}

const pageSize = 50;

function EvidencePage({ locale, filters, offset, version, onWithdrawn, onMore }: {
  locale: Locale;
  filters: string;
  offset: number;
  version: number;
  onWithdrawn: () => void;
  onMore?: () => void;
}) {
  const vi = locale === "vi";
  // One row over the page says whether there is more.
  const state = useAdminData<FitEvidence[]>(`/admin/fit-rules?${filters}&limit=${pageSize + 1}&offset=${offset}&v=${version}`);

  if (state.error) return <p role="alert">{vi ? "Không tải được bằng chứng tương thích." : "Could not load fit evidence."}</p>;
  if (!state.data) return <Loading locale={locale} rows={6} />;
  if (state.data.length === 0 && !offset) return <Nothing>{vi ? "Không có bằng chứng tương thích phù hợp." : "No matching fit evidence records."}</Nothing>;
  return <>
    {state.data.slice(0, pageSize).map((row) => (
      <EvidenceCard key={row.id} row={row} locale={locale} onWithdrawn={onWithdrawn} />
    ))}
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
    <div className="staff-panels">
      {Array.from({ length: pages }, (_, page) => (
        <EvidencePage key={page} locale={locale} filters={filters} offset={page * pageSize} version={version}
          onWithdrawn={() => setVersion((v) => v + 1)} onMore={page === pages - 1 ? () => setPages(pages + 1) : undefined} />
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
    <div className="staff-panels">
      <h1>{vi ? "Bằng chứng tương thích phụ kiện" : "Hardware fit evidence"}</h1>
      <p>
        {vi
          ? "Xem và thu hồi bằng chứng lắp ráp theo lô hàng. Thu hồi sẽ đánh dấu các lịch hẹn liên quan để cửa hàng xử lý."
          : "Review and withdraw lot-bound fit evidence. Withdrawing flags linked bookings and closes pending orders safely."}
      </p>

      <p>{vi
        ? "Để thêm bằng chứng, gửi kết quả kiểm tra lắp ráp, mã hàng và lô phụ kiện cho người quản lý triển khai để họ ghi nhận."
        : "To add evidence, send the workshop fit check, SKU and accessory lot to the deployment maintainer for registration."}</p>

      <div className="admin-panel catalog-filter-bar">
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

      <EvidenceList key={filters} locale={locale} filters={filters} />
    </div>
  );
}
