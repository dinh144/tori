import { useEffect, useRef, useState } from "react";
import { RequestError } from "./staff-request";

// The server's limits, checked in the browser first so a wrong file is named before anything is sent.
export const maxBytes = 8 * 1024 * 1024;
export const photoTypes = ["image/jpeg", "image/png"];
/** The server processes one photo at a time and answers 503 to the others: wait this long, then give up. */
export const busyWaits = [1000, 2000, 4000];

/** XMLHttpRequest, because fetch does not report how much of the body has been sent. */
export function sendPhoto<T>(url: string, file: File, progress: (percent: number) => void) {
  return new Promise<T>((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", url);
    xhr.setRequestHeader("Content-Type", "application/octet-stream");
    xhr.upload.onprogress = (event) => { if (event.lengthComputable) progress(Math.round(event.loaded / event.total * 100)); };
    xhr.onload = () => {
      if (xhr.status !== 201) return reject(new RequestError(xhr.status));
      try { resolve(JSON.parse(xhr.responseText) as T); } catch { reject(new RequestError(0)); }
    };
    xhr.onerror = () => reject(new RequestError(0));
    xhr.send(file);
  });
}

export const maxPhotos = 3;
/** A photo chosen for a form. One without a file is on the server already, one with an id has arrived. */
export type Picked = { key: string; file?: File; preview: string; id?: string; progress?: number };

const forget = (photos: Picked[]) => photos.forEach((photo) => { if (photo.file) URL.revokeObjectURL(photo.preview); });

/** The photos of one form. They stay while sending fails; `clear` drops them. */
export function usePhotos() {
  const [photos, setPhotos] = useState<Picked[]>([]);
  const [refused, setRefused] = useState<string[]>([]);
  const latest = useRef(photos);
  latest.current = photos;
  useEffect(() => () => forget(latest.current), []);
  function clear(next: Picked[] = []) {
    forget(latest.current);
    setPhotos(next);
    setRefused([]);
  }
  return { photos, setPhotos, refused, setRefused, clear };
}
export type Photos = ReturnType<typeof usePhotos>;

export class PhotoFailed extends Error {
  constructor(readonly file: string, readonly status: number) { super(); }
}

/** Sends what has not arrived yet, one at a time, and answers with the ids in order. */
export async function uploadPhotos(url: string, { photos, setPhotos }: Photos, vi: boolean, step: (text: string) => void) {
  const update = (key: string, fields: Partial<Picked>) => setPhotos((items) => items.map((item) => item.key === key ? { ...item, ...fields } : item));
  const ids: string[] = [];
  for (const [index, photo] of photos.entries()) {
    let { id } = photo;
    if (!id && photo.file) {
      step(vi ? `Đang tải ảnh ${index + 1}/${photos.length}…` : `Uploading photo ${index + 1} of ${photos.length}…`);
      for (let attempt = 0; !id; attempt += 1) {
        try {
          id = (await sendPhoto<{ id: string }>(url, photo.file, (progress) => update(photo.key, { progress }))).id;
        } catch (failure) {
          const status = failure instanceof RequestError ? failure.status : 0;
          if (status !== 503 || attempt >= busyWaits.length) {
            update(photo.key, { progress: undefined });
            throw new PhotoFailed(photo.file.name, status);
          }
          step(vi ? "Máy chủ đang bận, đang thử lại…" : "The server is busy, trying again…");
          await new Promise((done) => setTimeout(done, busyWaits[attempt]));
        }
      }
      // A photo that arrived is kept for the next try.
      update(photo.key, { id, progress: undefined });
    }
    if (id) ids.push(id);
  }
  return ids;
}

/** The server no longer holds what had arrived: the next try uploads the files again. */
export const uploadAgain = ({ setPhotos }: Photos) => setPhotos((items) => items.map((item) => item.file ? { ...item, id: undefined } : item));

export function photoReason(status: number, vi: boolean) {
  if ([413, 415, 422].includes(status)) return vi ? "Không đọc được ảnh này. Hãy bỏ ảnh hoặc chọn ảnh JPEG hay PNG khác, tối đa 8 MiB và 4096 px mỗi chiều." : "This photo cannot be read. Remove it, or choose another JPEG or PNG up to 8 MiB and 4096 px per side.";
  if (status === 429) return vi ? "Bạn đã tải lên quá nhiều ảnh. Hãy thử lại sau một phút. Nếu vẫn không được, hãy bỏ các ảnh rồi gửi, hoặc thử lại vào ngày mai." : "You have uploaded too many photos. Try again in a minute. If that does not work, remove the photos and send, or try again tomorrow.";
  if (status === 401) return vi ? "Phiên đăng nhập đã hết. Hãy đăng nhập lại ở một thẻ khác rồi gửi lại." : "Your sign-in has ended. Sign in again in another tab, then send again.";
  return vi ? "Chưa tải được ảnh lên. Hãy bấm gửi lại." : "The photo could not be uploaded. Send again.";
}
