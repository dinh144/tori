import { PhotoPicker } from "./photo-picker";
import { maxPhotos, photoReason, type PhotoFailed, type Photos } from "./photo-upload";

export { PhotoFailed, uploadAgain, uploadPhotos } from "./photo-upload";

export const notSent = ({ file, status }: PhotoFailed, vi: boolean) =>
  `${file}: ${photoReason(status, vi)} ${vi ? "Đánh giá chưa được gửi, nội dung vẫn còn." : "The review was not sent, and your text is still here."}`;

/** The photos in the form of a review. Loaded only for who may write one. */
export function ReviewPhotos({ chosen, vi, disabled, step, error, changed }: {
  chosen: Photos; vi: boolean; disabled: boolean; step: string; error: string; changed: (announcement: string) => void;
}) {
  return <>
    <PhotoPicker chosen={chosen} vi={vi} disabled={disabled} legend={vi ? "Ảnh (không bắt buộc)" : "Photos (optional)"} label={vi ? "Tệp ảnh cho đánh giá" : "Photo files of the review"}
      hint={vi ? `Tối đa ${maxPhotos} ảnh JPEG hoặc PNG, mỗi ảnh tối đa 8 MiB. Mọi người đều xem được: đừng chụp mặt người khác, giấy tờ hay địa chỉ.` : `Up to ${maxPhotos} JPEG or PNG photos, 8 MiB each at most. Everyone can see them: leave out other people, documents and addresses.`}
      changed={changed} />
    <p role="status">{step}</p>
    {error && <p role="alert">{error}</p>}
  </>;
}
