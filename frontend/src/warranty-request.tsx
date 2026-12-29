import { useRef, useState, type FormEvent } from "react";
import { ShopApiError, shopRequest } from "./api";
import type { Locale } from "./api";
import { Textarea } from "./components/ui/textarea";
import { PhotoPicker } from "./photo-picker";
import { maxPhotos, PhotoFailed, photoReason, uploadAgain, uploadPhotos, usePhotos } from "./photo-upload";
import { WaitButton } from "./states";
import type { Unit } from "./warranty-requests";

export function RequestForm({ path, unit, sent, locale }: { path: string; unit: Unit; sent: () => void; locale: Locale }) {
  const vi = locale === "vi";
  const key = useRef("");
  const sending = useRef(false);
  const chosen = usePhotos();
  const [busy, setBusy] = useState(false);
  const [step, setStep] = useState("");
  const [problem, setProblem] = useState("");

  function photoProblem({ file, status }: PhotoFailed) {
    const kept = vi ? "Yêu cầu chưa được gửi, nội dung bạn viết vẫn còn." : "The request was not sent, and your text is still here.";
    const reason = status === 409 ? vi ? "Sản phẩm này hiện không nhận yêu cầu. Hãy cập nhật trạng thái đơn." : "This item cannot take a request now. Refresh the order status."
      : [401, 404].includes(status) ? vi ? "Bạn không còn quyền mở đơn này trên trình duyệt này. Hãy đăng nhập hoặc mở lại liên kết đơn hàng." : "This browser can no longer open the order. Sign in or open the order link again."
      : photoReason(status, vi);
    return `${file}: ${reason} ${kept}`;
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (sending.current) return;
    const fault = new FormData(event.currentTarget).get("fault");
    sending.current = true;
    setBusy(true);
    setProblem("");
    chosen.setRefused([]);
    try {
      const ids = await uploadPhotos(`/api${path}/return-photos`, chosen, vi, setStep);
      setStep(vi ? "Đang gửi yêu cầu…" : "Sending the request…");
      // The same text and photos keep their key, so sending them again never makes a second request.
      key.current ||= crypto.randomUUID();
      await shopRequest(`${path}/warranty-requests`, "POST", { unit_id: unit.unit_id, fault, ...(ids.length && { photo_ids: ids }) }, { "Idempotency-Key": key.current });
      sent();
    } catch (error) {
      if (error instanceof PhotoFailed) {
        setProblem(photoProblem(error));
        return;
      }
      const { status, code } = error instanceof ShopApiError ? error : { status: 0, code: undefined };
      if (code === "photos_unavailable") {
        key.current = "";
        uploadAgain(chosen);
      }
      setProblem(code === "photos_unavailable" ? vi ? "Ảnh đã tải lên không còn dùng được. Hãy bấm gửi lại để tải ảnh lại." : "The uploaded photos can no longer be used. Send again to upload them again."
        : status === 422 ? vi ? "Hãy mô tả lỗi, tối đa 1000 ký tự." : "Describe the fault in up to 1000 characters."
        : status && status < 500 ? vi ? "Chưa gửi được yêu cầu cho sản phẩm này. Hãy cập nhật trạng thái đơn." : "This item cannot take a request now. Refresh the order status."
        : vi ? "Chưa xác nhận được kết quả. Hãy bấm gửi lại." : "The result is not confirmed. Send it again.");
    } finally {
      sending.current = false;
      setStep("");
      setBusy(false);
    }
  }

  return <details><summary>{vi ? "Gửi yêu cầu bảo hành" : "Request warranty service"}</summary>
    <form className="checkout-fields" onSubmit={(event) => void submit(event)}>
      <label>{vi ? "Mô tả lỗi" : "Describe the fault"}<Textarea name="fault" required maxLength={1000} disabled={busy} onChange={() => { key.current = ""; }} /></label>
      <PhotoPicker chosen={chosen} vi={vi} disabled={busy} legend={vi ? "Ảnh chỗ lỗi (không bắt buộc)" : "Photos of the fault (optional)"} label={vi ? "Tệp ảnh chỗ lỗi" : "Photo files of the fault"}
        hint={vi ? `Tối đa ${maxPhotos} ảnh JPEG hoặc PNG, mỗi ảnh tối đa 8 MiB và 4096 px mỗi chiều. Chỉ bạn và cửa hàng xem được.` : `Up to ${maxPhotos} JPEG or PNG photos, 8 MiB and 4096 px per side at most. Only you and the store can see them.`}
        // Another set of photos is another request.
        changed={(announcement) => { key.current = ""; setProblem(""); setStep(announcement); }} />
      <p role="status" className="warranty-step">{step}</p>
      <p>{vi ? "Cửa hàng sẽ xem và trả lời ngay tại đây. Gửi yêu cầu chưa có nghĩa là được bảo hành." : "The store reviews it and answers here. A request is not yet an accepted warranty."}</p>
      <WaitButton type="submit" busy={busy} error={problem}>{vi ? "Gửi yêu cầu" : "Send request"}</WaitButton>
    </form>
  </details>;
}
