import { useEffect, useRef, useState, type FormEvent } from "react";
import { ShopApiError, shopRequest } from "./api";
import type { Locale } from "./api";
import { Button } from "./components/ui/button";
import { Textarea } from "./components/ui/textarea";
import { FileDrop } from "./file-drop";
import { busyWaits, maxBytes, photoTypes, sendPhoto } from "./photo-upload";
import { RequestError } from "./staff-request";
import { WaitButton } from "./states";
import type { Unit } from "./warranty";

type Photo = { key: number; file: File; preview: string; id?: string; progress?: number };
const maxPhotos = 3;

export function RequestForm({ path, unit, sent, locale }: { path: string; unit: Unit; sent: () => void; locale: Locale }) {
  const vi = locale === "vi";
  const key = useRef("");
  const sending = useRef(false);
  const lastPhoto = useRef(0);
  const previews = useRef(new Set<string>());
  const drop = useRef<HTMLFieldSetElement>(null);
  const [photos, setPhotos] = useState<Photo[]>([]);
  const [busy, setBusy] = useState(false);
  const [step, setStep] = useState("");
  const [refused, setRefused] = useState<string[]>([]);
  const [problem, setProblem] = useState("");
  useEffect(() => {
    const made = previews.current;
    return () => made.forEach((url) => URL.revokeObjectURL(url));
  }, []);

  function add(files: File[]) {
    const wrong: string[] = [];
    const added: Photo[] = [];
    for (const file of files) {
      if (!photoTypes.includes(file.type)) wrong.push(`${file.name}: ${vi ? "không phải ảnh JPEG hay PNG." : "not a JPEG or PNG photo."}`);
      else if (file.size > maxBytes) wrong.push(`${file.name}: ${vi ? "lớn hơn 8 MiB." : "larger than 8 MiB."}`);
      else if (photos.length + added.length >= maxPhotos) wrong.push(`${file.name}: ${vi ? `chỉ gửi được tối đa ${maxPhotos} ảnh.` : `you can send ${maxPhotos} photos at most.`}`);
      else {
        const preview = URL.createObjectURL(file);
        previews.current.add(preview);
        added.push({ key: ++lastPhoto.current, file, preview });
      }
    }
    // Another set of photos is another request.
    if (added.length) { key.current = ""; setProblem(""); }
    setPhotos([...photos, ...added]);
    setRefused(wrong);
    setStep(added.length ? vi ? `Đã chọn ${photos.length + added.length}/${maxPhotos} ảnh.` : `${photos.length + added.length} of ${maxPhotos} photos chosen.` : "");
  }

  function remove(photo: Photo) {
    URL.revokeObjectURL(photo.preview);
    previews.current.delete(photo.preview);
    key.current = "";
    setPhotos(photos.filter((other) => other !== photo));
    setRefused([]);
    setProblem("");
    setStep(vi ? `Đã bỏ ${photo.file.name}.` : `${photo.file.name} removed.`);
    // The pressed button goes away with its photo.
    drop.current?.querySelector("button")?.focus();
  }

  const update = (photo: Photo, fields: Partial<Photo>) => setPhotos((items) => items.map((item) => item.key === photo.key ? { ...item, ...fields } : item));

  async function upload(photo: Photo) {
    for (let attempt = 0; ; attempt += 1) {
      try {
        return (await sendPhoto<{ id: string }>(`/api${path}/return-photos`, photo.file, (progress) => update(photo, { progress }))).id;
      } catch (failure) {
        if (!(failure instanceof RequestError && failure.status === 503 && attempt < busyWaits.length)) throw failure;
        setStep(vi ? "Máy chủ đang bận, đang thử lại…" : "The server is busy, trying again…");
        await new Promise((done) => setTimeout(done, busyWaits[attempt]));
      }
    }
  }

  function photoProblem(failure: unknown, { file }: Photo) {
    const status = failure instanceof RequestError ? failure.status : 0;
    const kept = vi ? "Yêu cầu chưa được gửi, nội dung bạn viết vẫn còn." : "The request was not sent, and your text is still here.";
    const reason = [413, 415, 422].includes(status) ? vi ? "Không đọc được ảnh này. Hãy bỏ ảnh hoặc chọn ảnh JPEG hay PNG khác, tối đa 8 MiB và 4096 px mỗi chiều." : "This photo cannot be read. Remove it, or choose another JPEG or PNG up to 8 MiB and 4096 px per side."
      : status === 429 ? vi ? "Bạn đã tải lên quá nhiều ảnh. Hãy thử lại sau một phút. Nếu vẫn không được, hãy bỏ các ảnh rồi gửi, hoặc thử lại vào ngày mai." : "You have uploaded too many photos. Try again in a minute. If that does not work, remove the photos and send, or try again tomorrow."
      : status === 409 ? vi ? "Sản phẩm này hiện không nhận yêu cầu. Hãy cập nhật trạng thái đơn." : "This item cannot take a request now. Refresh the order status."
      : [401, 404].includes(status) ? vi ? "Bạn không còn quyền mở đơn này trên trình duyệt này. Hãy đăng nhập hoặc mở lại liên kết đơn hàng." : "This browser can no longer open the order. Sign in or open the order link again."
      : vi ? "Chưa tải được ảnh lên. Hãy bấm gửi lại." : "The photo could not be uploaded. Send again.";
    return `${file.name}: ${reason} ${kept}`;
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (sending.current) return;
    const fault = new FormData(event.currentTarget).get("fault");
    sending.current = true;
    setBusy(true);
    setProblem("");
    setRefused([]);
    try {
      const ids: string[] = [];
      for (const [index, photo] of photos.entries()) {
        // A photo that arrived is kept for the next try.
        let { id } = photo;
        if (!id) {
          setStep(vi ? `Đang tải ảnh ${index + 1}/${photos.length}…` : `Uploading photo ${index + 1} of ${photos.length}…`);
          try {
            id = await upload(photo);
          } catch (failure) {
            update(photo, { progress: undefined });
            setProblem(photoProblem(failure, photo));
            return;
          }
          update(photo, { id, progress: undefined });
        }
        ids.push(id);
      }
      setStep(vi ? "Đang gửi yêu cầu…" : "Sending the request…");
      // The same text and photos keep their key, so sending them again never makes a second request.
      key.current ||= crypto.randomUUID();
      await shopRequest(`${path}/warranty-requests`, "POST", { unit_id: unit.unit_id, fault, ...(ids.length && { photo_ids: ids }) }, { "Idempotency-Key": key.current });
      sent();
    } catch (error) {
      const { status, code } = error instanceof ShopApiError ? error : { status: 0, code: undefined };
      if (code === "photos_unavailable") {
        key.current = "";
        setPhotos((items) => items.map((item) => ({ ...item, id: undefined })));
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
      <fieldset ref={drop} className="warranty-photos" disabled={busy}>
        <legend>{vi ? "Ảnh chỗ lỗi (không bắt buộc)" : "Photos of the fault (optional)"}</legend>
        <FileDrop accept={photoTypes.join()} label={vi ? "Tệp ảnh chỗ lỗi" : "Photo files of the fault"} button={vi ? "Chọn ảnh" : "Choose photos"} disabled={busy} onFiles={add}>
          {vi ? `Tối đa ${maxPhotos} ảnh JPEG hoặc PNG, mỗi ảnh tối đa 8 MiB và 4096 px mỗi chiều. Chỉ bạn và cửa hàng xem được.` : `Up to ${maxPhotos} JPEG or PNG photos, 8 MiB and 4096 px per side at most. Only you and the store can see them.`}
        </FileDrop>
        {photos.length > 0 && <ul aria-label={vi ? "Ảnh đã chọn" : "Chosen photos"}>{photos.map((photo) => <li key={photo.key}>
          <img src={photo.preview} alt="" />
          <div>
            <p className="wrap-anywhere">{photo.file.name}</p>
            {photo.progress !== undefined && <progress max={100} value={photo.progress} aria-label={`${vi ? "Đang tải" : "Uploading"} ${photo.file.name}`} />}
            <Button type="button" variant="outline" aria-label={`${vi ? "Bỏ" : "Remove"} ${photo.file.name}`} onClick={() => remove(photo)}>{vi ? "Bỏ ảnh" : "Remove"}</Button>
          </div>
        </li>)}</ul>}
      </fieldset>
      {refused.length > 0 && <p role="alert">{refused.join(" ")}</p>}
      <p role="status" className="warranty-step">{step}</p>
      <p>{vi ? "Cửa hàng sẽ xem và trả lời ngay tại đây. Gửi yêu cầu chưa có nghĩa là được bảo hành." : "The store reviews it and answers here. A request is not yet an accepted warranty."}</p>
      <WaitButton type="submit" busy={busy} error={problem}>{vi ? "Gửi yêu cầu" : "Send request"}</WaitButton>
    </form>
  </details>;
}
