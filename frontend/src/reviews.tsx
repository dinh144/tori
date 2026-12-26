import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link } from "react-router";
import { BadgeCheck, Star } from "lucide-react";
import type { Locale } from "./api";
import { ConfirmButton } from "./confirm-button";
import { Badge } from "./components/ui/badge";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { NativeSelect, NativeSelectOption } from "./components/ui/native-select";
import { Textarea } from "./components/ui/textarea";
import { request, RequestError, useAdminData } from "./staff-request";
import { Loading, WaitButton } from "./states";
import "./reviews.css";

type Props = { slug: string; locale: Locale };
export type Review = { id: string; rating: number; body: string; display_name: string | null; sample: boolean; created_at: string };
type Page = { real: { count: number; average: number | null }; samples: number; items: Review[] };
type Own = { id: string; rating: number; body: string; display_name: string | null; hidden: boolean };
type Purchase = { line_id: string; sku: string };
const pageSize = 10;

export function Entry({ review, vi }: { review: Review; vi: boolean }) {
  return <article>
    <strong><Star size={17} fill="currentColor" aria-hidden /> {review.rating}/5</strong>
    {review.sample ? <Badge variant="warning">{vi ? "Đánh giá mẫu" : "Sample review"}</Badge>
      : <span className="review-verified"><BadgeCheck size={17} aria-hidden /> {vi ? "Đã mua hàng" : "Verified buyer"}</span>}
    <p dir="auto">{review.body}</p>
    <small><bdi>{review.display_name ?? (vi ? "Người mua" : "Buyer")}</bdi> · <time dateTime={review.created_at}>
      {new Intl.DateTimeFormat(vi ? "vi-VN" : "en-US", { dateStyle: "medium", timeZone: "Asia/Ho_Chi_Minh" }).format(new Date(review.created_at))}</time></small>
  </article>;
}

function Fields({ vi, review, disabled }: { vi: boolean; review?: Own; disabled: boolean }) {
  return <>
    <label>{vi ? "Số sao" : "Rating"}
      <NativeSelect name="rating" defaultValue={review?.rating ?? ""} required disabled={disabled} autoFocus={!!review}>
        <NativeSelectOption value="" disabled>{vi ? "Chọn số sao" : "Choose a rating"}</NativeSelectOption>
        {[5, 4, 3, 2, 1].map(n => <NativeSelectOption key={n} value={n}>{n} / 5</NativeSelectOption>)}
      </NativeSelect>
    </label>
    <label>{vi ? "Nhận xét của bạn" : "Your review"}
      <Textarea name="body" required maxLength={2000} rows={4} defaultValue={review?.body} disabled={disabled} aria-describedby="review-privacy" />
    </label>
    <label>{vi ? "Tên hiển thị (không bắt buộc)" : "Display name (optional)"}
      <Input name="display_name" maxLength={40} autoComplete="off" defaultValue={review?.display_name ?? ""} disabled={disabled} aria-describedby="review-name" />
    </label>
    <small id="review-name">{vi ? "Tên ngắn, không dùng email hay số điện thoại. Để trống thì hiện là “Người mua”." : "A short name, not an email or phone number. Leave it empty to appear as “Buyer”."}</small>
    <small id="review-privacy">{vi ? "Nhận xét sẽ hiển thị công khai. Đừng ghi thông tin cá nhân hoặc mã đơn hàng." : "Your review will be public. Leave out personal details and order numbers."}</small>
  </>;
}

export function ProductReviews({ slug, locale }: Props) {
  const vi = locale === "vi";
  const path = "/products/" + encodeURIComponent(slug);
  const [offset, setOffset] = useState(0);
  const [version, setVersion] = useState(0);
  const { data: answer, error } = useAdminData<Page>(`${path}/reviews?limit=${pageSize}&offset=${offset}&v=${version}`);
  // The release before this one answers with a bare list; a page left open can meet it after a rollback.
  const page = Array.isArray(answer) ? undefined : answer;
  // The score stays on the page while the next one loads.
  const [last, setLast] = useState<Page>();
  if (page && page !== last) setLast(page);
  const data = page ?? last;
  const list = useRef<HTMLDivElement>(null);
  const [lines, setLines] = useState<Purchase[] | null>();
  const [own, setOwn] = useState<Own[]>([]);
  const [editing, setEditing] = useState<string>();
  // Its edit button takes the focus back when the form closes.
  const [edited, setEdited] = useState<string>();
  const [status, setStatus] = useState<"idle" | "failed" | "sending" | "saved" | "changed" | "deleted" | "error" | "stale" | "limit">("idle");
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    void Promise.all([
      request<Purchase[] | null>("/me" + path + "/review-lines", { signal }),
      request<Own[]>("/me" + path + "/reviews", { signal }),
    ]).then(([items, written]) => {
      if (signal.aborted) return;
      setLines(items);
      setOwn(written);
    }, () => {
      if (!signal.aborted) setStatus("failed");
    });
    return () => controller.abort();
  }, [path, version]);

  async function send(done: "saved" | "changed" | "deleted", target: string, options: RequestInit) {
    if (status === "sending") return;
    setStatus("sending");
    try {
      await request(target, options);
      setEditing(undefined);
      setOffset(0);
      setVersion(version + 1);
      setStatus(done);
    } catch (reason) {
      const code = reason instanceof RequestError ? reason.status : 0;
      setStatus(code === 429 ? "limit" : [401, 404, 409].includes(code) ? "stale" : "error");
    }
  }

  function submit(event: FormEvent<HTMLFormElement>, review?: Own) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const body = String(form.get("body")).trim();
    if (!body) {
      setStatus("error");
      return;
    }
    const words = { rating: Number(form.get("rating")), body, display_name: String(form.get("display_name")).trim() || null };
    if (review) void send("changed", "/me/reviews/" + review.id, { method: "PATCH", body: JSON.stringify(words) });
    else if (lines?.length) void send("saved", path + "/reviews", { method: "POST", body: JSON.stringify({ line_id: form.get("line") ?? lines[0].line_id, ...words }) });
  }

  function turn(next: number) {
    setOffset(next);
    list.current?.focus();
  }

  const sending = status === "sending";
  const total = data ? data.real.count + data.samples : 0;
  return <section className="reviews" aria-labelledby="review-title">
    <div>
      <h2 id="review-title">{vi ? "Đánh giá" : "Reviews"}</h2>
      {data?.real.average != null && <p className="review-score"><Star aria-hidden fill="currentColor" />
        {data.real.average.toLocaleString(locale, { maximumFractionDigits: 1 })} / 5
        <small>({data.real.count})</small></p>}
      {data && data.samples > 0 && <p className="review-samples">{data.real.count
        ? (vi ? `Có thêm ${data.samples} đánh giá mẫu, không tính vào điểm này.` : `Plus sample reviews, left out of this score: ${data.samples}.`)
        : (vi ? `Chưa có đánh giá thật. ${data.samples} đánh giá ở đây là đánh giá mẫu để trình diễn nên không có điểm trung bình.` : `No real reviews yet. Sample reviews shown here for demonstration: ${data.samples}. They get no average score.`)}</p>}
      {lines === null && <Link to="/account/login">{vi ? "Đăng nhập để đánh giá sau khi nhận hàng" : "Sign in to review a purchase after receipt"}</Link>}
      {lines?.length === 0 && !own.length && !sending && status !== "saved" && <p>{vi ? "Bạn chưa có sản phẩm đã nhận nào để đánh giá ở đây." : "No received purchases are available to review."}</p>}
      {own.map(review => <div className="review-own" key={review.id}>
        <h3>{vi ? "Đánh giá của bạn" : "Your review"}</h3>
        {editing === review.id ? <form onSubmit={event => submit(event, review)}>
          <Fields vi={vi} review={review} disabled={sending} />
          <div className="review-actions">
            <WaitButton type="submit" busy={sending}>{vi ? "Lưu đánh giá" : "Save review"}</WaitButton>
            <Button type="button" variant="outline" disabled={sending} onClick={() => setEditing(undefined)}>{vi ? "Hủy" : "Cancel"}</Button>
          </div>
        </form> : <>
          <p dir="auto">{review.rating}/5 · {review.body}</p>
          {review.hidden && <p>{vi ? "Cửa hàng đã ẩn đánh giá này. Bạn vẫn có thể xóa." : "The shop has hidden this review. You can still delete it."}</p>}
          <div className="review-actions">
            {!review.hidden && <Button type="button" variant="outline" disabled={sending} autoFocus={edited === review.id} onClick={() => { setStatus("idle"); setEditing(review.id); setEdited(review.id); }}>{vi ? "Sửa đánh giá" : "Edit review"}</Button>}
            <ConfirmButton locale={locale} disabled={sending} label={vi ? "Xóa đánh giá" : "Delete review"} title={vi ? "Xóa đánh giá của bạn?" : "Delete your review?"}
              text={vi ? "Nội dung bị xóa hẳn và không còn hiện ở trang sản phẩm." : "Its text is erased and no longer shown on the product page."}
              onConfirm={() => void send("deleted", "/me/reviews/" + review.id, { method: "DELETE" })} />
          </div>
        </>}
      </div>)}
      {lines?.length && data && !editing ? <form key={lines.length} onSubmit={event => submit(event)}>
        {lines.length > 1 && <label>{vi ? "Lần mua" : "Purchase"}
          <NativeSelect name="line" disabled={sending}>{lines.map((line, index) =>
            <NativeSelectOption key={line.line_id} value={line.line_id}>{index + 1} · {line.sku}</NativeSelectOption>)}</NativeSelect>
        </label>}
        <Fields vi={vi} disabled={sending} />
        <WaitButton type="submit" busy={sending} disabled={status === "stale"}>{vi ? "Đăng đánh giá" : "Publish review"}</WaitButton>
      </form> : null}
      {status === "saved" && <p role="status" className="notice" data-tone="success">{vi ? "Đã đăng đánh giá." : "Review published."}</p>}
      {status === "changed" && <p role="status" className="notice" data-tone="success">{vi ? "Đã lưu đánh giá." : "Review saved."}</p>}
      {status === "deleted" && <p role="status" className="notice" data-tone="success">{vi ? "Đã xóa đánh giá." : "Review deleted."}</p>}
      {status === "stale" && <p role="alert">{vi ? "Hãy tải lại trang để kiểm tra lần mua này." : "Reload to check this purchase again."}</p>}
      {status === "limit" && <p role="alert">{vi ? "Bạn đã gửi nhiều lần. Hãy thử lại sau 30 phút." : "Too many changes. Try again in 30 minutes."}</p>}
      {status === "error" && <p role="alert">{vi ? "Chưa lưu được. Hãy kiểm tra nội dung, tên hiển thị và thử lại." : "Could not save. Check your review and display name, then try again."}</p>}
      {status === "failed" && <p role="alert">{vi ? "Không kiểm tra được lần mua." : "Could not check your purchases."}</p>}
    </div>
    <div ref={list} tabIndex={-1} role="region" aria-label={vi ? "Danh sách đánh giá" : "Review list"}>
      {error || Array.isArray(answer) ? <p role="alert">{vi ? "Không tải được đánh giá." : "Could not load reviews."}</p>
        : !page ? <Loading locale={locale} rows={2} />
        : !page.items.length ? <p>{vi ? "Chưa có đánh giá nào cho sản phẩm này." : "No reviews for this product yet."}</p>
        : page.items.map(review => <Entry key={review.id} review={review} vi={vi} />)}
      {total > pageSize && <nav className="review-actions" aria-label={vi ? "Trang đánh giá" : "Review pages"}>
        <Button variant="outline" disabled={!offset} onClick={() => turn(offset - pageSize)}>{vi ? "Trang trước" : "Previous"}</Button>
        <span>{offset / pageSize + 1} / {Math.ceil(total / pageSize)}</span>
        <Button variant="outline" disabled={offset + pageSize >= total} onClick={() => turn(offset + pageSize)}>{vi ? "Trang sau" : "Next"}</Button>
      </nav>}
    </div>
  </section>;
}
