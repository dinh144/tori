import { useEffect, useState, type FormEvent } from "react";
import { Link } from "react-router";
import { BadgeCheck, Star } from "lucide-react";
import type { Locale } from "./api";
import { NativeSelect, NativeSelectOption } from "./components/ui/native-select";
import { Textarea } from "./components/ui/textarea";
import { request, RequestError, useAdminData } from "./staff-request";
import { Loading, WaitButton } from "./states";
import "./reviews.css";

type Props = { slug: string; locale: Locale };
export type Review = { rating: number; body: string };
type Purchase = { line_id: string; sku: string };

export function Entry({ review, vi }: { review: Review; vi: boolean }) {
  return <article>
    <strong><Star size={17} fill="currentColor" aria-hidden /> {review.rating}/5</strong>
    <span><BadgeCheck size={17} aria-hidden /> {vi ? "Đã mua hàng" : "Verified buyer"}</span>
    <p dir="auto">{review.body}</p>
  </article>;
}

export function ProductReviews({ slug, locale }: Props) {
  const vi = locale === "vi";
  const path = "/products/" + encodeURIComponent(slug);
  const { data, setData, error } = useAdminData<Review[]>(path + "/reviews");
  const [lines, setLines] = useState<Purchase[] | null>();
  const [status, setStatus] = useState<"idle" | "failed" | "sending" | "saved" | "error" | "stale">("idle");
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    void request<Purchase[] | null>("/me" + path + "/review-lines", { signal }).then(items => {
      if (!signal.aborted) setLines(items);
    }, () => {
      if (signal.aborted) return;
      setStatus("failed");
    });
    return () => controller.abort();
  }, [path]);

  async function publish(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!lines || !data || status === "sending") return;
    const form = new FormData(event.currentTarget);
    const line_id = form.get("line") ?? lines[0].line_id;
    const body = String(form.get("body")).trim();
    if (!body) {
      setStatus("error");
      return;
    }
    setStatus("sending");
    try {
      const saved = await request<Review>(path + "/reviews", {
        method: "POST", body: JSON.stringify({ line_id, body, rating: Number(form.get("rating")) }),
      });
      setData([saved, ...data]);
      setLines(lines.filter(line => line.line_id !== line_id));
      setStatus("saved");
    } catch (reason) {
      setStatus(reason instanceof RequestError && [401, 404, 409].includes(reason.status) ? "stale" : "error");
    }
  }

  const sending = status === "sending";
  return <section className="reviews" aria-labelledby="review-title">
    <div>
      <h2 id="review-title">{vi ? "Đánh giá từ người mua" : "Buyer reviews"}</h2>
      {data?.length ? <p className="review-score"><Star aria-hidden fill="currentColor" />
        {(data.reduce((sum, item) => sum + item.rating, 0) / data.length).toLocaleString(locale, { maximumFractionDigits: 1 })} / 5
        <small>({data.length})</small></p> : null}
      {lines === null && <Link to="/account/login">{vi ? "Đăng nhập để đánh giá sau khi nhận hàng" : "Sign in to review a purchase after receipt"}</Link>}
      {lines?.length === 0 && status !== "saved" && <p>{vi ? "Bạn chưa có sản phẩm đã nhận nào để đánh giá ở đây." : "No received purchases are available to review."}</p>}
      {lines?.length && data ? <form key={lines.length} onSubmit={publish}>
        {lines.length > 1 && <label>{vi ? "Lần mua" : "Purchase"}
          <NativeSelect name="line" disabled={sending}>{lines.map((line, index) =>
            <NativeSelectOption key={line.line_id} value={line.line_id}>{index + 1} · {line.sku}</NativeSelectOption>)}</NativeSelect>
        </label>}
        <label>{vi ? "Số sao" : "Rating"}
          <NativeSelect name="rating" defaultValue="" required disabled={sending}>
            <NativeSelectOption value="" disabled>{vi ? "Chọn số sao" : "Choose a rating"}</NativeSelectOption>
            {[5, 4, 3, 2, 1].map(n => <NativeSelectOption key={n} value={n}>{n} / 5</NativeSelectOption>)}
          </NativeSelect>
        </label>
        <label>{vi ? "Nhận xét của bạn" : "Your review"}
          <Textarea name="body" required maxLength={2000} rows={4} disabled={sending} aria-describedby="review-privacy" />
        </label>
        <small id="review-privacy">{vi ? "Nhận xét sẽ hiển thị công khai. Đừng ghi thông tin cá nhân hoặc mã đơn hàng." : "Your review will be public. Leave out personal details and order numbers."}</small>
        <WaitButton type="submit" busy={sending} disabled={status === "stale"}>{vi ? "Đăng đánh giá" : "Publish review"}</WaitButton>
      </form> : null}
      {status === "saved" && <p role="status" className="notice" data-tone="success">{vi ? "Đã đăng đánh giá." : "Review published."}</p>}
      {status === "stale" && <p role="alert">{vi ? "Hãy tải lại trang để kiểm tra lần mua này." : "Reload to check this purchase again."}</p>}
      {status === "error" && <p role="alert">{vi ? "Chưa đăng được. Hãy kiểm tra nội dung và thử lại." : "Could not publish. Check your review and try again."}</p>}
      {status === "failed" && <p role="alert">{vi ? "Không kiểm tra được lần mua." : "Could not check your purchases."}</p>}
    </div>
    <div>
      {error ? <p role="alert">{vi ? "Không tải được đánh giá." : "Could not load reviews."}</p>
        : !data ? <Loading locale={locale} rows={2} />
        : !data.length ? <p>{vi ? "Chưa có đánh giá nào cho sản phẩm này." : "No reviews for this product yet."}</p>
        : data.map((review, i) => <Entry key={i} review={review} vi={vi} />)}
    </div>
  </section>;
}
