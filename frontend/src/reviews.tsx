import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link } from "react-router";
import { BadgeCheck, Star } from "lucide-react";
import type { Locale } from "./api";
import { ConfirmButton } from "./confirm-button";
import { FaultPhotos } from "./fault-photos";
import { extraPart } from "./lazy-page";
import type { PhotoPicker } from "./photo-picker";
import { maxPhotos, PhotoFailed, photoReason, uploadAgain, uploadPhotos, usePhotos } from "./photo-upload";
import { Badge } from "./components/ui/badge";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { NativeSelect, NativeSelectOption } from "./components/ui/native-select";
import { Textarea } from "./components/ui/textarea";
import { request, RequestError, useAdminData } from "./staff-request";
import { Loading, WaitButton } from "./states";
import "./reviews.css";

type Props = { slug: string; locale: Locale };
export type Review = { id: string; rating: number; body: string; display_name: string | null; sample: boolean; created_at: string; photo_ids?: string[] };
type Page = { real: { count: number; average: number | null }; samples: number; items: Review[] };
type Own = { id: string; rating: number; body: string; display_name: string | null; hidden: boolean; photo_ids?: string[]; reason?: string | null };
type Purchase = { line_id: string; sku: string };
const pageSize = 10;
const ReportButton = extraPart(async () => (await import("./discussion")).ReportButton);

function Photos({ review, vi, from = "/api/review-photos/" }: { review: { display_name: string | null; photo_ids?: string[] }; vi: boolean; from?: string }) {
  if (!review.photo_ids?.length) return null;
  const by = review.display_name ?? (vi ? "người mua" : "a buyer");
  return <FaultPhotos locale={vi ? "vi" : "en"} sources={review.photo_ids.map((id) => from + id)}
    label={(index) => vi ? `Ảnh ${index + 1} trong đánh giá của ${by}` : `Photo ${index + 1} in the review by ${by}`} />;
}

export function Entry({ review, vi, photosFrom }: { review: Review; vi: boolean; photosFrom?: string }) {
  return <article>
    <strong><Star size={17} fill="currentColor" aria-hidden /> {review.rating}/5</strong>
    {review.sample ? <Badge variant="warning">{vi ? "Đánh giá mẫu" : "Sample review"}</Badge>
      : <span className="review-verified"><BadgeCheck size={17} aria-hidden /> {vi ? "Đã mua hàng" : "Verified buyer"}</span>}
    <p dir="auto">{review.body}</p>
    <Photos review={review} vi={vi} from={photosFrom} />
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
  const [status, setStatus] = useState<"idle" | "failed" | "sending" | "saved" | "changed" | "deleted" | "error" | "stale" | "conflict" | "limit">("idle");
  // Loaded with the answer that shows a form, so nothing moves when it comes.
  const [Picker, setPicker] = useState<typeof PhotoPicker>();
  const chosen = usePhotos();
  const [uploading, setUploading] = useState(false);
  const busy = useRef(false);
  const [step, setStep] = useState("");
  const [photoError, setPhotoError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    void Promise.all([
      request<Purchase[] | null>("/me" + path + "/review-lines", { signal }),
      request<Own[]>("/me" + path + "/reviews", { signal }),
    ]).then(async ([items, written]) => {
      const found = items?.length || written.length ? (await import("./photo-picker")).PhotoPicker : undefined;
      if (signal.aborted) return;
      if (found) setPicker(() => found);
      setLines(items);
      setOwn(written);
    }, () => {
      if (!signal.aborted) setStatus("failed");
    });
    return () => controller.abort();
  }, [path, version]);

  async function send(done: "saved" | "changed" | "deleted", target: string, method: string, words?: object) {
    // Two presses in one frame both see the old state.
    if (busy.current) return;
    busy.current = true;
    setStatus("sending");
    setPhotoError("");
    chosen.setRefused([]);
    try {
      let body: string | undefined;
      if (words) {
        setUploading(true);
        const photo_ids = await uploadPhotos("/api/review-photos", chosen, vi, setStep);
        // An edit names them even when none is left; a new review only when it has some.
        body = JSON.stringify({ ...words, ...((photo_ids.length || method === "PATCH") && { photo_ids }) });
      }
      await request(target, { method, body });
      chosen.clear();
      setEditing(undefined);
      setOffset(0);
      setVersion(version + 1);
      setStatus(done);
    } catch (reason) {
      if (reason instanceof PhotoFailed) {
        setPhotoError(`${reason.file}: ${photoReason(reason.status, vi)} ${vi ? "Đánh giá chưa được gửi, nội dung vẫn còn." : "The review was not sent, and your text is still here."}`);
        setStatus("idle");
        return;
      }
      const { status: code, code: why } = reason instanceof RequestError ? reason : { status: 0, code: undefined };
      const lost = why === "photos_unavailable"; // Uploaded again on the next press.
      if (lost) uploadAgain(chosen);
      setStatus(code === 429 ? "limit" : lost ? "conflict" : [401, 404, 409].includes(code) ? "stale" : "error");
    } finally {
      busy.current = false;
      setUploading(false);
      setStep("");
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
    if (review) void send("changed", "/me/reviews/" + review.id, "PATCH", words);
    else if (lines?.length) void send("saved", path + "/reviews", "POST", { line_id: form.get("line") ?? lines[0].line_id, ...words });
  }

  const sending = status === "sending" || uploading;
  const photoFields = Picker && <>
    <Picker chosen={chosen} vi={vi} disabled={sending} legend={vi ? "Ảnh (không bắt buộc)" : "Photos (optional)"} label={vi ? "Tệp ảnh cho đánh giá" : "Photo files of the review"}
      hint={vi ? `Tối đa ${maxPhotos} ảnh JPEG hoặc PNG, mỗi ảnh tối đa 8 MiB. Mọi người đều xem được: đừng chụp mặt người khác, giấy tờ hay địa chỉ.` : `Up to ${maxPhotos} JPEG or PNG photos, 8 MiB each at most. Everyone can see them: leave out other people, documents and addresses.`}
      changed={(announcement) => { setPhotoError(""); setStep(announcement); }} />
    <p role="status">{step}</p>
    {photoError && <p role="alert">{photoError}</p>}
  </>;

  function edit(review?: Own) {
    setStatus("idle");
    setPhotoError("");
    setStep("");
    chosen.clear(review?.photo_ids?.map((id) => ({ key: id, id, preview: "/api/me/review-photos/" + id })));
    setEditing(review?.id);
    if (review) setEdited(review.id);
  }

  function turn(next: number) {
    setOffset(next);
    list.current?.focus();
  }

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
          {photoFields}
          <div className="review-actions">
            <WaitButton type="submit" busy={sending}>{vi ? "Lưu đánh giá" : "Save review"}</WaitButton>
            <Button type="button" variant="outline" disabled={sending} onClick={() => edit()}>{vi ? "Hủy" : "Cancel"}</Button>
          </div>
        </form> : <>
          <p dir="auto">{review.rating}/5 · {review.body}</p>
          {!review.hidden && <Photos review={review} vi={vi} from="/api/me/review-photos/" />}
          {review.hidden && <p>{vi ? "Cửa hàng đã ẩn đánh giá này. Bạn vẫn có thể xóa." : "The shop has hidden this review. You can still delete it."}</p>}
          {review.hidden && review.reason && <p>{vi ? "Lý do: " : "Reason: "}{review.reason}</p>}
          <div className="review-actions">
            {!review.hidden && <Button type="button" variant="outline" disabled={sending} autoFocus={edited === review.id} onClick={() => edit(review)}>{vi ? "Sửa đánh giá" : "Edit review"}</Button>}
            <ConfirmButton locale={locale} disabled={sending} label={vi ? "Xóa đánh giá" : "Delete review"} title={vi ? "Xóa đánh giá của bạn?" : "Delete your review?"}
              text={vi ? "Nội dung bị xóa hẳn và không còn hiện ở trang sản phẩm." : "Its text is erased and no longer shown on the product page."}
              onConfirm={() => void send("deleted", "/me/reviews/" + review.id, "DELETE")} />
          </div>
        </>}
      </div>)}
      {lines?.length && data && !editing ? <form key={lines.length} onSubmit={event => submit(event)}>
        {lines.length > 1 && <label>{vi ? "Lần mua" : "Purchase"}
          <NativeSelect name="line" disabled={sending}>{lines.map((line, index) =>
            <NativeSelectOption key={line.line_id} value={line.line_id}>{index + 1} · {line.sku}</NativeSelectOption>)}</NativeSelect>
        </label>}
        <Fields vi={vi} disabled={sending} />
        {photoFields}
        <WaitButton type="submit" busy={sending} disabled={status === "stale"}>{vi ? "Đăng đánh giá" : "Publish review"}</WaitButton>
      </form> : null}
      {status === "saved" && <p role="status" className="notice" data-tone="success">{vi ? "Đã đăng đánh giá." : "Review published."}</p>}
      {status === "changed" && <p role="status" className="notice" data-tone="success">{vi ? "Đã lưu đánh giá." : "Review saved."}</p>}
      {status === "deleted" && <p role="status" className="notice" data-tone="success">{vi ? "Đã xóa đánh giá." : "Review deleted."}</p>}
      {status === "stale" && <p role="alert">{vi ? "Hãy tải lại trang để kiểm tra lần mua này." : "Reload to check this purchase again."}</p>}
      {status === "conflict" && <p role="alert">{vi ? "Chưa lưu được. Hãy bấm gửi lại; nếu vẫn không được, tải lại trang." : "Could not save. Send again; if that fails, reload the page."}</p>}
      {status === "limit" && <p role="alert">{vi ? "Bạn đã gửi nhiều lần. Hãy thử lại sau 30 phút." : "Too many changes. Try again in 30 minutes."}</p>}
      {status === "error" && <p role="alert">{vi ? "Chưa lưu được. Hãy kiểm tra nội dung, tên hiển thị và thử lại." : "Could not save. Check your review and display name, then try again."}</p>}
      {status === "failed" && <p role="alert">{vi ? "Không kiểm tra được lần mua." : "Could not check your purchases."}</p>}
    </div>
    <div ref={list} tabIndex={-1} role="region" aria-label={vi ? "Danh sách đánh giá" : "Review list"}>
      {error || Array.isArray(answer) ? <p role="alert">{vi ? "Không tải được đánh giá." : "Could not load reviews."}</p>
        : !page ? <Loading locale={locale} rows={2} />
        : !page.items.length ? <p>{vi ? "Chưa có đánh giá nào cho sản phẩm này." : "No reviews for this product yet."}</p>
        : page.items.map(review => <div key={review.id}>
          <Entry review={review} vi={vi} />
          <ReportButton kind="review" id={review.id} of={review.display_name ?? (vi ? "Người mua" : "Buyer")} locale={locale} />
        </div>)}
      {total > pageSize && <nav className="review-actions" aria-label={vi ? "Trang đánh giá" : "Review pages"}>
        <Button variant="outline" disabled={!offset} onClick={() => turn(offset - pageSize)}>{vi ? "Trang trước" : "Previous"}</Button>
        <span>{offset / pageSize + 1} / {Math.ceil(total / pageSize)}</span>
        <Button variant="outline" disabled={offset + pageSize >= total} onClick={() => turn(offset + pageSize)}>{vi ? "Trang sau" : "Next"}</Button>
      </nav>}
    </div>
  </section>;
}
