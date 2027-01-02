import { useState, type FormEvent } from "react";
import { Link } from "react-router";
import type { Locale } from "./api";
import { Badge } from "./components/ui/badge";
import { Button } from "./components/ui/button";
import { NativeSelect } from "./components/ui/native-select";
import { Textarea } from "./components/ui/textarea";
import { Entry, type Review } from "./reviews";
import { DraftButton } from "./staff-draft";
import { request, useAdminData } from "./staff-request";
import { ErrorState, Loading, Nothing, PageHeader, WaitButton } from "./states";
import { saved } from "./staff-saved";
import "./review-desk.css";

type Managed = Review & { hidden: boolean; slug: string; product: string };
type Summary = { text: string | null; real: number; used: number; samples: number; minimum: number; left_out: number };
const pageSize = 20;

type ListProps = { data: Managed[] | undefined; setData: (rows: Managed[]) => void; error: boolean; locale: Locale; retry?: () => void };

function ReviewList({ data, setData, error, locale, retry }: ListProps) {
  const vi = locale === "vi";
  const [saving, setSaving] = useState(false);
  const [failed, setFailed] = useState<string>();
  const [selected, setSelected] = useState<string>();
  async function change(event: FormEvent<HTMLFormElement>, item: Managed) {
    event.preventDefault();
    if (!data || saving) return;
    const reason = String(new FormData(event.currentTarget).get("reason")).trim();
    if (!reason) return;
    const hidden = !item.hidden;
    setSaving(true);
    setFailed(undefined);
    try {
      await request("/admin/reviews/" + item.id, { method: "PATCH", body: JSON.stringify({ hidden, reason }) });
      setData(data.map(row => row.id === item.id ? { ...row, hidden } : row));
      saved(vi ? "Đã lưu thay đổi." : "Change saved.");
    } catch {
      setFailed(item.id);
    } finally {
      setSaving(false);
    }
  }
  const reasonField = (item: Managed) => <>
    <label>{vi ? "Lý do thay đổi" : "Reason for change"}
      <Textarea name="reason" required maxLength={500} disabled={saving} aria-describedby={retry ? `review-reason-help-${item.id}` : undefined} />
    </label>
    {retry && <p id={`review-reason-help-${item.id}`}>{vi ? "Người viết sẽ thấy lý do này." : "The author will see this reason."}</p>}
    <WaitButton type="submit" busy={saving} error={failed === item.id
      ? (vi ? "Chưa cập nhật được đánh giá. Lý do vẫn còn trong ô nhập." : "Couldn’t update the review. Reason retained.") : ""}>
      {item.hidden ? (vi ? "Hiện lại đánh giá" : "Restore review") : (vi ? "Ẩn đánh giá" : "Hide review")}
    </WaitButton>
  </>;
  const entry = (item: Managed) => <>
    {item.hidden && <Badge variant="secondary">{vi ? "Đang ẩn" : "Hidden"}</Badge>}
    <Entry review={item} vi={vi} photosFrom="/api/admin/review-photos/" />
  </>;
  return <div className={retry ? "review-moderation-list" : undefined}>
    {!retry && !!data?.length && <p><small>{vi ? "Người viết sẽ đọc được lý do bạn ghi khi ẩn đánh giá của họ." : "The author will read the reason you write when you hide their review."}</small></p>}
    {error && (retry ? <ErrorState title={vi ? "Không thể tải đánh giá." : "Could not load reviews."}
      action={<Button variant="outline" onClick={retry}>{vi ? "Thử lại" : "Retry"}</Button>} />
      : <p role="alert">{vi ? "Không thể tải đánh giá." : "Could not load reviews."}</p>)}
    {!data && !error && <Loading locale={locale} rows={2}>{retry ? (vi ? "Đang tải đánh giá…" : "Loading reviews…") : undefined}</Loading>}
    {data?.length === 0 && <Nothing>{retry ? (vi ? "Không có đánh giá phù hợp" : "No matching reviews") : (vi ? "Chưa có đánh giá." : "No reviews yet.")}</Nothing>}
    {data?.map(item => retry ? <div className="review-moderation-row" key={item.id}>
      <div>
        <Link to={"/admin/products/" + item.slug}>{item.product}</Link>
        {entry(item)}
      </div>
      <details open={selected === item.id}>
        <summary onClick={event => {
          event.preventDefault();
          setSelected(selected === item.id ? undefined : item.id);
        }}>{vi ? "Xem xét" : "Review"}</summary>
        <form key={String(item.hidden)} onSubmit={event => change(event, item)}>
          {reasonField(item)}
        </form>
      </details>
    </div> : <form key={item.id + item.hidden} onSubmit={event => change(event, item)}>
      {entry(item)}{reasonField(item)}
    </form>)}
  </div>;
}

export function ReviewDesk({ slug, locale }: { slug: string; locale: Locale }) {
  const list = useAdminData<Managed[]>("/admin/products/" + encodeURIComponent(slug) + "/reviews");
  const vi = locale === "vi";
  const [summary, setSummary] = useState<Summary>();
  return <section className="reviews admin-panel">
    <div>
    <h2>{vi ? "Đánh giá" : "Reviews"}</h2>
    <DraftButton<Summary> locale={locale} path={"/admin/products/" + encodeURIComponent(slug) + "/review-summary"} body={{ locale }}
      label={vi ? "Tóm tắt đánh giá" : "Summarise reviews"} use={setSummary} />
    {summary && <div role="status" className="my-4">
      {summary.text && <><p className="whitespace-pre-line">{summary.text}</p>
        <p><strong>{vi ? `AI tóm tắt từ ${summary.used} đánh giá thật${summary.used < summary.real ? ` mới nhất trong ${summary.real}` : ""}.` : `Written by AI from ${summary.used < summary.real ? `the newest ${summary.used} of ${summary.real}` : summary.used} real reviews.`}</strong></p>
        <p>{vi ? `Đã đọc ${summary.used} đánh giá thật, chưa đọc ${summary.real - summary.used}. Bản tóm tắt có thể thiếu lời chê; hãy dựa vào chính các đánh giá bên dưới.`
          : `Real reviews read: ${summary.used}, left out: ${summary.real - summary.used}. The summary may leave complaints out; the reviews below are what counts.`}</p></>}
      {!summary.text && <p>{!summary.real && summary.samples
        ? vi ? "Chỉ có đánh giá mẫu, chưa có đánh giá thật nào để tóm tắt." : "There are only sample reviews, no real ones to summarise."
        : vi ? `Cần ít nhất ${summary.minimum} đánh giá thật để tóm tắt, hiện có ${summary.real}.` : `A summary needs at least ${summary.minimum} real reviews; there are ${summary.real} now.`}</p>}
      {summary.samples > 0 && <p>{vi ? `Không tính ${summary.samples} đánh giá mẫu.` : `Sample reviews not counted: ${summary.samples}.`}</p>}
    </div>}
    </div>
    <ReviewList {...list} locale={locale} />
  </section>;
}

export function AllReviews({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const [sample, setSample] = useState("");
  const [hidden, setHidden] = useState("");
  const [offset, setOffset] = useState(0);
  const query = new URLSearchParams({ limit: String(pageSize), offset: String(offset), ...(sample && { sample }), ...(hidden && { hidden }) });
  const [version, setVersion] = useState(0);
  const { data, setData, error } = useAdminData<{ items: Managed[]; more: boolean }>(`/admin/reviews?${query}&v=${version}`);
  return <section className="review-moderation">
    <PageHeader title={vi ? "Duyệt đánh giá" : "Moderate reviews"} />
    <div className="review-moderation-filters">
      <label>{vi ? "Loại" : "Kind"}<NativeSelect value={sample} onChange={event => { setSample(event.target.value); setOffset(0); }}>
        <option value="">{vi ? "Tất cả" : "All"}</option>
        <option value="false">{vi ? "Của người mua" : "From buyers"}</option>
        <option value="true">{vi ? "Đánh giá mẫu" : "Sample reviews"}</option>
      </NativeSelect></label>
      <label>{vi ? "Trạng thái" : "Status"}<NativeSelect value={hidden} onChange={event => { setHidden(event.target.value); setOffset(0); }}>
        <option value="">{vi ? "Tất cả" : "All"}</option>
        <option value="false">{vi ? "Đang hiện" : "Shown"}</option>
        <option value="true">{vi ? "Đang ẩn" : "Hidden"}</option>
      </NativeSelect></label>
    </div>
    <div className="reviews review-all"><ReviewList key={String(query)} retry={() => setVersion(value => value + 1)} data={data?.items} setData={items => data && setData({ ...data, items })} error={error} locale={locale} /></div>
    {(offset > 0 || data?.more) && <div className="review-actions">
      <Button variant="outline" disabled={!offset} onClick={() => setOffset(offset - pageSize)}>{vi ? "Trang trước" : "Previous"}</Button>
      <Button variant="outline" disabled={!data?.more} onClick={() => setOffset(offset + pageSize)}>{vi ? "Trang sau" : "Next"}</Button>
    </div>}
  </section>;
}
