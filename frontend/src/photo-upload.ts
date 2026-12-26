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
