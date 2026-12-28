import { useEffect, useRef, useState } from "react";

// Apart from the upload, which only a form loads.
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
