import { useRef } from "react";
import { Button } from "./components/ui/button";
import { FileDrop } from "./file-drop";
import { maxBytes, maxPhotos, photoTypes, type Photos, type Picked } from "./photo-upload";
import "./photo-picker.css";

/** Choosing and dropping up to three photos for a form. `changed` hears what to announce. */
export function PhotoPicker({ chosen, vi, legend, label, hint, disabled, compact, changed }: {
  chosen: Photos; vi: boolean; legend?: string; label: string; hint: string; disabled?: boolean; compact?: boolean; changed: (announcement: string) => void;
}) {
  const box = useRef<HTMLFieldSetElement>(null);
  const { photos, setPhotos, refused, setRefused } = chosen;
  const name = (photo: Picked, index: number) => photo.file?.name ?? (vi ? `Ảnh ${index + 1}` : `Photo ${index + 1}`);

  function add(files: File[]) {
    const wrong: string[] = [];
    const added: Picked[] = [];
    for (const file of files) {
      if (!photoTypes.includes(file.type)) wrong.push(`${file.name}: ${vi ? "không phải ảnh JPEG hay PNG." : "not a JPEG or PNG photo."}`);
      else if (file.size > maxBytes) wrong.push(`${file.name}: ${vi ? "lớn hơn 8 MiB." : "larger than 8 MiB."}`);
      else if (photos.length + added.length >= maxPhotos) wrong.push(`${file.name}: ${vi ? `chỉ gửi được tối đa ${maxPhotos} ảnh.` : `you can send ${maxPhotos} photos at most.`}`);
      else added.push({ key: crypto.randomUUID(), file, preview: URL.createObjectURL(file) });
    }
    const total = photos.length + added.length;
    setPhotos([...photos, ...added]);
    setRefused(wrong);
    if (added.length) changed(vi ? `Đã chọn ${total}/${maxPhotos} ảnh.` : `${total} of ${maxPhotos} photos chosen.`);
  }

  function remove(photo: Picked, index: number) {
    if (photo.file) URL.revokeObjectURL(photo.preview);
    setPhotos(photos.filter((other) => other !== photo));
    setRefused([]);
    changed(vi ? `Đã bỏ ${name(photo, index)}.` : `${name(photo, index)} removed.`);
    // The pressed button goes away with its photo.
    box.current?.querySelector("button")?.focus();
  }

  return <fieldset ref={box} className="photo-picker" data-compact={compact || undefined} disabled={disabled}>
    {legend && <legend>{legend}</legend>}
    <FileDrop accept={photoTypes.join()} label={label} button={vi ? "Chọn ảnh" : "Choose photos"} disabled={!!disabled} onFiles={add}>{hint}</FileDrop>
    {photos.length > 0 && <ul aria-label={vi ? "Ảnh đã chọn" : "Chosen photos"}>{photos.map((photo, index) => <li key={photo.key}>
      <img src={photo.preview} alt="" />
      <div>
        <p className="wrap-anywhere">{name(photo, index)}</p>
        {photo.progress !== undefined && <progress max={100} value={photo.progress} aria-label={`${vi ? "Đang tải" : "Uploading"} ${name(photo, index)}`} />}
        <Button type="button" variant="outline" aria-label={`${vi ? "Bỏ" : "Remove"} ${name(photo, index)}`} onClick={() => remove(photo, index)}>{vi ? "Bỏ ảnh" : "Remove"}</Button>
      </div>
    </li>)}</ul>}
    {refused.length > 0 && <p role="alert">{refused.join(" ")}</p>}
  </fieldset>;
}
