import { useState, type FormEvent } from "react";
import type { Locale } from "./api";
import { Textarea } from "./components/ui/textarea";
import { Entry, type Review } from "./reviews";
import { request, useAdminData } from "./staff-request";
import { Loading, Nothing, WaitButton } from "./states";
import { saved } from "./staff-saved";

type Managed = Review & { id: string; hidden: boolean };

export function ReviewDesk({ slug, locale }: { slug: string; locale: Locale }) {
  const vi = locale === "vi";
  const { data, setData, error } = useAdminData<Managed[]>("/admin/products/" + encodeURIComponent(slug) + "/reviews");
  const [saving, setSaving] = useState(false);
  const [failed, setFailed] = useState(false);
  async function change(event: FormEvent<HTMLFormElement>, item: Managed) {
    event.preventDefault();
    if (!data || saving) return;
    const reason = String(new FormData(event.currentTarget).get("reason")).trim();
    const hidden = !item.hidden;
    setSaving(true);
    setFailed(false);
    try {
      await request("/admin/reviews/" + item.id, { method: "PATCH", body: JSON.stringify({ hidden, reason }) });
      setData(data.map(row => row.id === item.id ? { ...row, hidden } : row));
      saved(vi ? "Đã lưu thay đổi." : "Change saved.");
    } catch {
      setFailed(true);
    } finally {
      setSaving(false);
    }
  }
  return <section className="reviews admin-panel">
    <h2>{vi ? "Đánh giá từ người mua" : "Buyer reviews"}</h2>
    <div>
      {error && <p role="alert">{vi ? "Không thể tải đánh giá." : "Could not load reviews."}</p>}
      {!data && !error && <Loading locale={locale} rows={2} />}
      {data?.length === 0 && <Nothing next={vi ? "Đánh giá hiện ở đây khi khách đã nhận hàng viết đánh giá." : "Reviews appear here once customers who received the product write them."}>{vi ? "Chưa có đánh giá." : "No reviews yet."}</Nothing>}
      {data?.map(item => <form key={item.id + item.hidden} onSubmit={event => change(event, item)}>
        <Entry review={item} vi={vi} />
        <label>{vi ? "Lý do thay đổi" : "Reason for change"}<Textarea name="reason" required maxLength={500} disabled={saving} /></label>
        <WaitButton type="submit" busy={saving} error={failed ? vi ? "Không thể cập nhật đánh giá." : "Could not update reviews." : ""}>{item.hidden ? (vi ? "Hiện lại đánh giá" : "Restore review") : (vi ? "Ẩn đánh giá" : "Hide review")}</WaitButton>
      </form>)}
    </div>
  </section>;
}
