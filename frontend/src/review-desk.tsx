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
import { Loading, Nothing, WaitButton } from "./states";
import { saved } from "./staff-saved";

type Managed = Review & { hidden: boolean; slug: string; product: string };
type Summary = { text: string | null; real: number; used: number; samples: number; minimum: number; left_out: number };
const pageSize = 20;

type ListProps = { data: Managed[] | undefined; setData: (rows: Managed[]) => void; error: boolean; locale: Locale; link?: boolean };

function ReviewList({ data, setData, error, locale, link }: ListProps) {
  const vi = locale === "vi";
  const [saving, setSaving] = useState(false);
  const [failed, setFailed] = useState<string>();
  async function change(event: FormEvent<HTMLFormElement>, item: Managed) {
    event.preventDefault();
    if (!data || saving) return;
    const reason = String(new FormData(event.currentTarget).get("reason")).trim();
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
  return <div>
      {!!data?.length && <p><small>{vi ? "Người viết sẽ đọc được lý do bạn ghi khi ẩn đánh giá của họ." : "The author will read the reason you write when you hide their review."}</small></p>}
      {error && <p role="alert">{vi ? "Không thể tải đánh giá." : "Could not load reviews."}</p>}
      {!data && !error && <Loading locale={locale} rows={2} />}
      {data?.length === 0 && <Nothing next={vi ? "Đánh giá hiện ở đây khi khách đã nhận hàng viết đánh giá." : "Reviews appear here once customers who received the product write them."}>{vi ? "Chưa có đánh giá." : "No reviews yet."}</Nothing>}
      {data?.map(item => <form key={item.id + item.hidden} onSubmit={event => change(event, item)}>
        {link && <Link to={"/admin/products/" + item.slug}>{item.product}</Link>}
        <Entry review={item} vi={vi} photosFrom="/api/admin/review-photos/" />
        {item.hidden && <p><Badge variant="secondary">{vi ? "Đang ẩn" : "Hidden"}</Badge></p>}
        <label>{vi ? "Lý do thay đổi" : "Reason for change"}<Textarea name="reason" required maxLength={500} disabled={saving} /></label>
        <WaitButton type="submit" busy={saving} error={failed === item.id ? vi ? "Không thể cập nhật đánh giá." : "Could not update reviews." : ""}>{item.hidden ? (vi ? "Hiện lại đánh giá" : "Restore review") : (vi ? "Ẩn đánh giá" : "Hide review")}</WaitButton>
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
  const { data, setData, error } = useAdminData<{ items: Managed[]; more: boolean }>(`/admin/reviews?${query}`);
  return <section className="admin-panel">
    <h1>{vi ? "Đánh giá" : "Reviews"}</h1>
    <div className="mb-4 grid gap-2 sm:grid-cols-2">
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
    <div className="reviews review-all"><ReviewList link data={data?.items} setData={items => data && setData({ ...data, items })} error={error} locale={locale} /></div>
    <div className="review-actions">
      <Button variant="outline" disabled={!offset} onClick={() => setOffset(offset - pageSize)}>{vi ? "Trang trước" : "Previous"}</Button>
      <Button variant="outline" disabled={!data?.more} onClick={() => setOffset(offset + pageSize)}>{vi ? "Trang sau" : "Next"}</Button>
    </div>
  </section>;
}
