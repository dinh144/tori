import { Camera, Search } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import type { Locale } from "./api";
import { Button } from "./components/ui/button";
import { requestError, RequestError } from "./staff-request";
import { PageHeader } from "./states";
import "./scan-label.css";

type Result = { found: boolean; slug?: string; section?: "bikes" | "gear"; name?: string; message?: string };

export function ScanLabel({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const input = useRef<HTMLInputElement>(null);
  const outcome = useRef<HTMLHeadingElement>(null);
  const [selected, setSelected] = useState<{ file: File; preview: string }>();
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<Result>();
  const [error, setError] = useState<string>();

  useEffect(() => {
    if (selected) return () => URL.revokeObjectURL(selected.preview);
  }, [selected]);

  // The send button is gone or was disabled by now: keep keyboard users at the answer.
  useEffect(() => {
    if (result || error) outcome.current?.focus();
  }, [result, error, selected]);

  function pick(files: FileList | null) {
    const file = files?.[0];
    if (!file) return;
    setResult(undefined);
    if (!["image/jpeg", "image/png"].includes(file.type) || !file.size || file.size > 4 * 1024 * 1024) {
      setSelected(undefined);
      setError("invalid");
    } else {
      setSelected({ file, preview: URL.createObjectURL(file) });
      setError(undefined);
    }
    if (input.current) input.current.value = "";
  }

  async function send(file: File) {
    setBusy(true);
    setResult(undefined);
    setError(undefined);
    try {
      const response = await fetch(`/api/scan-label?locale=${locale}`, {
        method: "POST",
        headers: { "Content-Type": file.type },
        body: file,
      });
      if (!response.ok) throw await requestError(response);
      const answer: Result = await response.json();
      setResult(answer);
    } catch (reason) {
      setError(reason instanceof RequestError ? reason.code ?? (reason.status === 413 ? "file_too_large" : "unknown") : "unknown");
    } finally {
      setBusy(false);
    }
  }

  const invalid = error === "invalid" || error === "unsupported_format" || error === "file_too_large";
  const unavailable = error === "ai_unavailable";
  const unreadable = result?.message === "unreadable";
  const failed = !!error || unreadable;
  const replace = invalid || unreadable;
  const pickLabel = selected || replace ? (vi ? "Chọn ảnh khác" : "Choose another photo")
    : (vi ? "Chụp hoặc chọn ảnh" : "Take or choose photo");
  const search = <Button variant={unavailable || (result && !result.found && !unreadable) ? "default" : "ghost"}
    type="button" popoverTarget="search-bar"><Search aria-hidden />{vi ? "Tìm bằng chữ" : "Search by text"}</Button>;

  return <section className="scan-page">
    <PageHeader title={vi ? "Tìm sản phẩm bằng ảnh" : "Find a product by photo"} />
    <div className="scan-layout">
      <div className="scan-file">
        <input ref={input} type="file" accept="image/jpeg,image/png" hidden onChange={(event) => pick(event.target.files)} />
        {selected ? <>
          <img src={selected.preview} alt={vi ? "Ảnh đã chọn" : "Chosen photo"} />
          <p>{selected.file.name}</p>
        </> : <>
          <h2>{vi ? "Chụp rõ nhãn hoặc mã vạch" : "Get a clear photo of the label or barcode"}</h2>
          <p>{vi ? "Ảnh JPEG hoặc PNG, tối đa 4 MiB." : "JPEG or PNG, up to 4 MiB."}</p>
        </>}
        {!replace && <Button variant={selected ? "ghost" : "default"} disabled={busy} onClick={() => input.current?.click()}>
          <Camera aria-hidden />{pickLabel}
        </Button>}
      </div>
      <div className="scan-answer">
        {!selected && !failed && <p>{vi ? "Chưa chọn ảnh" : "No photo selected"}</p>}
        {(result || error) && <h2 ref={outcome} tabIndex={-1}>
          {failed ? (vi ? "Chưa đọc được nhãn" : "Couldn’t read the label") : result?.found
            ? <>{vi ? "Sản phẩm gợi ý:" : "Suggested product:"} <strong>{result.name}</strong></>
            : (vi ? "Không tìm thấy sản phẩm" : "No product found")}
        </h2>}
        {failed && <p>{invalid ? (vi ? "Chọn ảnh JPEG hoặc PNG tối đa 4 MiB." : "Choose a JPEG or PNG up to 4 MiB.")
          : unavailable ? (vi ? "Hiện không thể đọc nhãn." : "Label scanning is unavailable right now.")
          : unreadable ? (vi ? "Nhãn bị mờ. Hãy chụp lại." : "Label unclear. Take another photo.")
          : (vi ? "Chưa xử lý được ảnh." : "Couldn’t process the photo.")}</p>}
        <p id="scan-photo-notice">{vi
          ? "Khi bạn bấm gửi, Anthropic nhận ảnh để đọc nhãn. Tori không lưu ảnh. Hãy giữ thông tin cá nhân ngoài khung ảnh."
          : "When you choose to send it, Anthropic receives the photo to read the label. Tori does not store it. Keep personal information out of the photo."}</p>
        {replace && <Button onClick={() => input.current?.click()}>{pickLabel}</Button>}
        {selected && !result && !replace && !unavailable && <Button aria-describedby="scan-photo-notice" disabled={busy} onClick={() => void send(selected.file)}>
          {error ? (vi ? "Gửi lại ảnh" : "Resend photo") : (vi ? "Gửi ảnh để đọc nhãn" : "Send photo to read label")}
        </Button>}
        <p role="status">{busy && (vi ? "Đang đọc nhãn…" : "Reading label…")}</p>
        {result?.found && result.slug && result.section && <Button render={<Link to={`/${result.section}/${encodeURIComponent(result.slug)}`} />}>
          {vi ? "Xem sản phẩm" : "View product"}
        </Button>}
        {search}
      </div>
    </div>
  </section>;
}
