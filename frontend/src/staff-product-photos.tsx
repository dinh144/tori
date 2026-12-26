import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useParams } from "react-router";
import type { Locale } from "./api";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { FileDrop } from "./file-drop";
import { request, RequestError, useAdminData } from "./staff-request";
import { Loading, Nothing, WaitButton } from "./states";
import { saved } from "./staff-saved";

type Photo = { id: string; url: string; alt_vi: string; alt_en: string; retired: boolean };
type Queued = { key: number; file: File; preview: string; alt_vi: string; alt_en: string; progress?: number; note?: string; failed?: boolean };

// The server's limits, checked here first so a wrong file is named before anything is sent.
const maxBytes = 8 * 1024 * 1024;
const maxPhotos = 12;
const fileSize = (bytes: number) => bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MiB`;
/** The server processes one photo at a time and answers 503 to the others: wait this long, then give up. */
const busyWaits = [1000, 2000, 4000];

/** XMLHttpRequest, because fetch does not report how much of the body has been sent. */
function send(url: string, file: File, progress: (percent: number) => void) {
  return new Promise<Photo>((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", url);
    xhr.setRequestHeader("Content-Type", "application/octet-stream");
    xhr.upload.onprogress = (event) => { if (event.lengthComputable) progress(Math.round(event.loaded / event.total * 100)); };
    xhr.onload = () => {
      if (xhr.status !== 201) return reject(new RequestError(xhr.status));
      try { resolve(JSON.parse(xhr.responseText) as Photo); } catch { reject(new RequestError(0)); }
    };
    xhr.onerror = () => reject(new RequestError(0));
    xhr.send(file);
  });
}

function ProductPhotos({ locale, slug }: { locale: Locale; slug: string }) {
  const vi = locale === "vi";
  const product = `/admin/products/${encodeURIComponent(slug)}`;
  const path = `${product}/photos`;
  const { data, setData, error } = useAdminData<Photo[]>(path);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("");
  const [failure, setFailure] = useState("");
  const active = data?.filter((photo) => !photo.retired) ?? [];
  const [queue, setQueue] = useState<Queued[]>([]);
  const lastKey = useRef(0);
  const previews = useRef(new Set<string>());
  useEffect(() => () => previews.current.forEach((url) => URL.revokeObjectURL(url)), []);

  const problem = (failure: unknown) => {
    const code = failure instanceof RequestError ? failure.status : 0;
    return code === 409 ? (vi ? "Bộ ảnh đã thay đổi hoặc đã đầy. Hãy tải lại trang." : "The gallery changed or is full. Reload the page.")
      : [413, 415, 422].includes(code) ? (vi ? "Chọn ảnh JPEG hoặc PNG hợp lệ, tối đa 8 MiB và 4096 px mỗi chiều." : "Choose a valid JPEG or PNG, up to 8 MiB and 4096 px per side.")
      : code === 503 ? (vi ? "Máy chủ đang bận hoặc chưa sẵn sàng. Hãy thử lại sau." : "The server is busy or unavailable. Try again later.")
      : (vi ? "Không thể lưu ảnh." : "Could not save the photo.");
  };
  const update = (key: number, fields: Partial<Queued>) => setQueue((items) => items.map((item) => item.key === key ? { ...item, ...fields } : item));

  function add(files: File[]) {
    const refused: string[] = [];
    const added: Queued[] = [];
    let room = maxPhotos - active.length - queue.length;
    for (const file of files) {
      if (!["image/jpeg", "image/png"].includes(file.type)) refused.push(`${file.name}: ${vi ? "không phải JPEG hay PNG." : "not a JPEG or PNG."}`);
      else if (file.size > maxBytes) refused.push(`${file.name}: ${vi ? "lớn hơn 8 MiB." : "larger than 8 MiB."}`);
      else if (room <= 0) refused.push(`${file.name}: ${vi ? "bộ ảnh chỉ chứa 12 ảnh đang dùng." : "a gallery holds 12 active photos."}`);
      else {
        room -= 1;
        const preview = URL.createObjectURL(file);
        previews.current.add(preview);
        added.push({ key: ++lastKey.current, file, preview, alt_vi: "", alt_en: "" });
      }
    }
    setQueue((items) => [...items, ...added]);
    setStatus(refused.join(" "));
  }

  function drop(item: Queued) {
    URL.revokeObjectURL(item.preview);
    previews.current.delete(item.preview);
    setQueue((items) => items.filter((other) => other.key !== item.key));
  }

  /** Sends the files one after another; a failed one stays in the queue with its reason. */
  async function upload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!data || busy || !queue.length) return;
    setBusy(true);
    setStatus("");
    let rows = data;
    let failed = 0;
    for (const item of queue) {
      const url = `/api${path}?${new URLSearchParams({ alt_vi: item.alt_vi.trim(), alt_en: item.alt_en.trim() })}`;
      for (let attempt = 0; ; attempt += 1) {
        try {
          update(item.key, { progress: 0, note: undefined, failed: false });
          const photo = await send(url, item.file, (progress) => update(item.key, { progress }));
          rows = [...rows.filter((row) => !row.retired), photo, ...rows.filter((row) => row.retired)];
          setData(rows);
          drop(item);
        } catch (failure) {
          if (failure instanceof RequestError && failure.status === 503 && attempt < busyWaits.length) {
            update(item.key, { progress: undefined, note: vi ? `Máy chủ đang bận, thử lại lần ${attempt + 1}/${busyWaits.length}…` : `Server busy, retry ${attempt + 1} of ${busyWaits.length}…` });
            await new Promise((done) => setTimeout(done, busyWaits[attempt]));
            continue;
          }
          failed += 1;
          update(item.key, { progress: undefined, note: problem(failure), failed: true });
        }
        break;
      }
    }
    const done = queue.length - failed;
    setStatus(failed ? (vi ? `Đã tải ${done} ảnh, ${failed} ảnh chưa tải được.` : `${done} uploaded, ${failed} failed.`)
      : (vi ? "Đã lưu ảnh." : "Photo changes saved."));
    setBusy(false);
  }

  async function change(action: () => Promise<void>) {
    if (!data || busy) return;
    setBusy(true);
    setStatus("");
    setFailure("");
    try {
      await action();
      saved(vi ? "Đã lưu ảnh." : "Photo changes saved.");
    } catch (error) {
      setFailure(problem(error));
    } finally {
      setBusy(false);
    }
  }

  function altFields(photo: Photo) {
    return <>
      <label>{vi ? "Mô tả ảnh tiếng Việt" : "Vietnamese alt text"}<Input name="alt_vi" defaultValue={photo.alt_vi} maxLength={300} required /></label>
      <label>{vi ? "Mô tả ảnh tiếng Anh" : "English alt text"}<Input name="alt_en" defaultValue={photo.alt_en} maxLength={300} required /></label>
    </>;
  }

  function save(event: FormEvent<HTMLFormElement>, photo: Photo) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    const alt = { alt_vi: String(fields.get("alt_vi")).trim(), alt_en: String(fields.get("alt_en")).trim() };
    void change(async () => {
      const saved = await request<Photo>(`${path}/${photo.id}`, { method: "PATCH", body: JSON.stringify(alt) });
      setData(data!.map((row) => row.id === photo.id ? saved : row));
    });
  }

  function move(index: number, step: number) {
    const previous = active.map((photo) => photo.id);
    const ids = [...previous];
    [ids[index], ids[index + step]] = [ids[index + step], ids[index]];
    void change(async () => {
      const ordered = await request<Photo[]>(`${path}/order`, { method: "PUT", body: JSON.stringify({ previous, ids }) });
      setData([...ordered, ...data!.filter((row) => row.retired)]);
    });
  }

  function retire(photo: Photo) {
    void change(async () => {
      const saved = await request<Photo>(`${path}/${photo.id}/retire`, { method: "POST" });
      setData([...data!.filter((row) => row.id !== photo.id), saved]);
    });
  }

  return <>
    <Link className="back-link" to={product}>← {vi ? "Sản phẩm" : "Product"}</Link>
    <h1>{vi ? "Ảnh sản phẩm" : "Product photos"}</h1>
    <p className="wrap-anywhere">{slug}</p>
    <p>{vi ? "Ảnh đầu tiên hiển thị trên danh sách. Ngừng dùng ảnh không thay đổi đơn hàng đã đặt." : "The first photo appears in listings. Retiring a photo does not change placed orders."}</p>
    <form className="admin-panel mb-3" onSubmit={(event) => void upload(event)}>
      <h2>{vi ? "Tải ảnh lên" : "Upload photos"}</h2>
      <fieldset disabled={busy}>
        <FileDrop accept="image/jpeg,image/png" label={vi ? "Tệp ảnh" : "Image files"} button={vi ? "Chọn ảnh" : "Choose photos"} disabled={busy} onFiles={add}>
          {vi ? "Kéo ảnh vào đây hoặc chọn từ máy. JPEG hoặc PNG, tối đa 8 MiB và 4096 px mỗi chiều." : "Drop photos here or choose them. JPEG or PNG, up to 8 MiB and 4096 px per side."}
        </FileDrop>
        {!!queue.length && <ul className="grid list-none gap-3 p-0" aria-label={vi ? "Ảnh chờ tải lên" : "Photos to upload"}>
          {queue.map((item) => <li key={item.key} className="grid gap-3 rounded-lg border border-(--line) p-3 sm:grid-cols-[8rem_minmax(0,1fr)]">
            <img className="aspect-square w-32 rounded-lg bg-(--stage) object-contain" src={item.preview} alt="" />
            <div role="group" aria-label={item.file.name}>
              <p className="wrap-anywhere">{item.file.name} · {fileSize(item.file.size)}</p>
              <label>{vi ? "Mô tả ảnh tiếng Việt" : "Vietnamese alt text"}<Input value={item.alt_vi} maxLength={300} required pattern=".*\S.*" onChange={(event) => update(item.key, { alt_vi: event.target.value })} /></label>
              <label>{vi ? "Mô tả ảnh tiếng Anh" : "English alt text"}<Input value={item.alt_en} maxLength={300} required pattern=".*\S.*" onChange={(event) => update(item.key, { alt_en: event.target.value })} /></label>
              {item.progress !== undefined && <div role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={item.progress} aria-label={`${vi ? "Đang tải" : "Uploading"} ${item.file.name}`} className="my-2 h-1.5 overflow-hidden rounded-full bg-(--stage)">
                <div className="h-full bg-(--inverse) transition-transform duration-300 ease-linear motion-reduce:transition-none" style={{ transform: `translateX(${item.progress - 100}%)` }} />
              </div>}
              {item.note && <p role={item.failed ? "alert" : "status"} className="notice" data-tone={item.failed ? undefined : "info"}>{item.note}</p>}
              <Button type="button" variant="ghost" aria-label={`${vi ? "Bỏ" : "Remove"} ${item.file.name}`} onClick={() => drop(item)}>{vi ? "Bỏ" : "Remove"}</Button>
            </div>
          </li>)}
        </ul>}
        <WaitButton type="submit" busy={busy} disabled={!data || !queue.length}>{vi ? "Tải ảnh lên" : "Upload"}</WaitButton>
        <p role="status">{status}</p>
      </fieldset>
    </form>
    {error ? <p role="alert">{vi ? "Không tải được bộ ảnh." : "Could not load the gallery."}</p>
      : !data ? <Loading locale={locale} rows={2} />
      : !data.length ? <Nothing next={vi ? "Chọn ảnh ở biểu mẫu trên để tải lên." : "Choose photos in the form above to upload them."}>{vi ? "Chưa có ảnh tải lên." : "No uploaded photos yet."}</Nothing>
      : <div className="grid gap-3 lg:grid-cols-2">{data.map((photo, index) => <form className="admin-panel" key={photo.id} aria-label={`${vi ? "Ảnh" : "Photo"} ${index + 1}`} onSubmit={(event) => save(event, photo)}>
        <h2>{vi ? "Ảnh" : "Photo"} {index + 1}{photo.retired && (vi ? " · Đã ngừng dùng" : " · Retired")}</h2>
        <img className="my-2 aspect-video w-full object-contain" src={photo.url} alt={photo[vi ? "alt_vi" : "alt_en"]} loading="lazy" />
        {!photo.retired && <fieldset disabled={busy}>
          {altFields(photo)}
          <div className="flex flex-wrap gap-2">
            <WaitButton type="submit" busy={busy} error={failure}>{vi ? "Lưu mô tả" : "Save alt text"}</WaitButton>
            <WaitButton type="button" busy={busy} error={failure} variant="outline" disabled={index === 0} onClick={() => move(index, -1)}>{vi ? "Đưa lên" : "Move up"}</WaitButton>
            <WaitButton type="button" busy={busy} error={failure} variant="outline" disabled={index + 1 === active.length} onClick={() => move(index, 1)}>{vi ? "Đưa xuống" : "Move down"}</WaitButton>
            <WaitButton type="button" busy={busy} error={failure} variant="outline" onClick={() => retire(photo)}>{vi ? "Ngừng dùng" : "Retire"}</WaitButton>
          </div>
        </fieldset>}
      </form>)}</div>}
  </>;
}

type VideoRecord = {
  product_slug: string;
  provider: "self" | "youtube" | "vimeo";
  source_url: string;
  embed_url: string;
  title_vi: string;
  title_en: string;
  poster_path: string | null;
  rights_record: string;
  revision: number;
};

function ProductVideoEditor({ locale, slug }: { locale: Locale; slug: string }) {
  const vi = locale === "vi";
  const path = `/admin/products/${encodeURIComponent(slug)}/video`;
  const { data, setData, error } = useAdminData<VideoRecord | null>(path);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("");
  const [failure, setFailure] = useState("");

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const fields = new FormData(event.currentTarget);
    const poster = String(fields.get("poster_path") ?? "").trim();
    setBusy(true);
    setStatus("");
    setFailure("");
    try {
      const updated = await request<VideoRecord>(path, {
        method: "PUT",
        body: JSON.stringify({
          source_url: String(fields.get("source_url") ?? "").trim(),
          title_vi: String(fields.get("title_vi") ?? "").trim(),
          title_en: String(fields.get("title_en") ?? "").trim(),
          rights_record: String(fields.get("rights_record") ?? "").trim(),
          poster_path: poster || null,
          revision: data?.revision ?? null,
        }),
      });
      setData(updated);
      setStatus(vi ? "Đã lưu video chính hãng." : "Official video saved.");
    } catch (err) {
      const code = err instanceof RequestError ? err.status : 0;
      setFailure(code === 409
        ? (vi ? "Video đã thay đổi. Hãy tải lại trang trước khi lưu." : "The video changed. Reload before saving.")
        : code === 422
          ? (vi ? "Dùng đường dẫn YouTube, Vimeo (https://) hoặc tệp MP4/WebM nội bộ hợp lệ." : "Use a valid https:// YouTube, Vimeo, or same-origin MP4/WebM path.")
          : (vi ? "Không thể lưu video chính hãng." : "Could not save the official video."));
    } finally {
      setBusy(false);
    }
  }

  async function remove() {
    if (busy || !data) return;
    setBusy(true);
    setStatus("");
    setFailure("");
    try {
      await request(path, { method: "DELETE" });
      setData(null);
      setStatus(vi ? "Đã gỡ video chính hãng." : "Official video removed.");
    } catch {
      setFailure(vi ? "Không thể gỡ video chính hãng." : "Could not remove the official video.");
    } finally {
      setBusy(false);
    }
  }

  return <section className="admin-panel" aria-labelledby="official-video-heading">
    <h2 id="official-video-heading">{vi ? "Video chính hãng" : "Official video"}</h2>
    <p>{vi ? "Tối đa 1 video cho mỗi sản phẩm. Video chỉ tải khi khách bấm xem." : "At most one video per product. It loads only after the visitor clicks."}</p>
    {error ? <p role="alert">{vi ? "Không tải được thông tin video." : "Could not load video details."}</p>
      : <form key={data ? `v-${data.revision}` : "none"} onSubmit={(event) => void save(event)}>
        <fieldset disabled={busy}>
          <label>{vi ? "Nguồn video (YouTube, Vimeo hoặc .mp4/.webm nội bộ)" : "Video URL (YouTube, Vimeo, or same-origin .mp4/.webm)"}
            <Input name="source_url" defaultValue={data?.source_url ?? ""} maxLength={500} required />
          </label>
          <label>{vi ? "Tiêu đề tiếng Việt" : "Vietnamese title"}
            <Input name="title_vi" defaultValue={data?.title_vi ?? ""} maxLength={200} required />
          </label>
          <label>{vi ? "Tiêu đề tiếng Anh" : "English title"}
            <Input name="title_en" defaultValue={data?.title_en ?? ""} maxLength={200} required />
          </label>
          <label>{vi ? "Ghi nhận bản quyền / nguồn hãng" : "Rights record / maker credit"}
            <Input name="rights_record" defaultValue={data?.rights_record ?? ""} maxLength={300} required />
          </label>
          <label>{vi ? "Ảnh bìa nội bộ (tùy chọn)" : "Local poster path (optional)"}
            <Input name="poster_path" defaultValue={data?.poster_path ?? ""} maxLength={300} placeholder="/photos/..." />
          </label>
          <div className="flex flex-wrap gap-2">
            <WaitButton type="submit" busy={busy}>{vi ? "Lưu video" : "Save video"}</WaitButton>
            {data && <WaitButton type="button" variant="outline" busy={busy} onClick={() => void remove()}>{vi ? "Gỡ video" : "Remove video"}</WaitButton>}
          </div>
          {status && <p role="status" className="notice" data-tone="success">{status}</p>}
          {failure && <p role="alert">{failure}</p>}
        </fieldset>
      </form>}
  </section>;
}

export function StaffProductPhotos({ locale }: { locale: Locale }) {
  const { slug = "" } = useParams();
  return <>
    <ProductPhotos key={slug} locale={locale} slug={slug} />
    <ProductVideoEditor key={`video:${slug}`} locale={locale} slug={slug} />
  </>;
}
