import { Camera, Search } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import type { Locale } from "./api";
import { Button } from "./components/ui/button";
import { requestError, RequestError } from "./staff-request";

type Result = { found: boolean; slug?: string; section?: "bikes" | "gear"; name?: string; message?: string };

export function ScanLabel({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const input = useRef<HTMLInputElement>(null);
  const outcome = useRef<HTMLDivElement>(null);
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
  }, [result, error]);

  function pick(files: FileList | null) {
    const file = files?.[0];
    if (!file) return;
    setSelected({ file, preview: URL.createObjectURL(file) });
    setResult(undefined);
    setError(undefined);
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

  return <section style={{ maxWidth: "40rem", margin: "0 auto", padding: "1rem" }}>
    <h1>{vi ? "Chụp nhãn tìm sản phẩm" : "Scan a label to find a product"}</h1>
    <p id="scan-photo-notice">{vi
      ? "Chụp ảnh nhãn, mã vạch hoặc hộp sản phẩm. Khi bạn bấm gửi, Anthropic sẽ nhận ảnh để đọc nhãn. Tori không lưu ảnh. Đừng để thông tin cá nhân xuất hiện trong ảnh."
      : "Take a photo of the label, barcode or box. When you choose to send it, Anthropic receives the photo to read the label. Tori does not store it. Keep personal information out of the photo."}</p>

    <div style={{ display: "flex", gap: ".5rem", flexWrap: "wrap" }}>
      <Button aria-describedby="scan-photo-notice" disabled={busy} onClick={() => input.current?.click()}>
        <Camera aria-hidden /> {vi ? "Chụp ảnh hoặc chọn từ thư viện" : "Take a photo or choose one"}
      </Button>
      <input ref={input} type="file" accept="image/jpeg,image/png" hidden
        onChange={(e) => pick(e.target.files)} />
    </div>

    {selected && <>
      <img src={selected.preview} alt={vi ? "Ảnh đã chọn" : "Chosen photo"} style={{ maxWidth: "100%", marginTop: "1rem", borderRadius: "var(--radius-sm)" }} />
      {!result && <p><Button aria-describedby="scan-photo-notice" disabled={busy} onClick={() => void send(selected.file)}>
        {vi ? "Gửi ảnh để đọc nhãn" : "Send photo to read label"}
      </Button></p>}
    </>}

    <div ref={outcome} tabIndex={-1}>
    <p role="status">{busy ? (vi ? "Đang đọc nhãn…" : "Reading the label…") : result?.found && result.name && <>
      {vi ? "Sản phẩm gợi ý:" : "Suggested product:"} <strong>{result.name}</strong>
    </>}</p>

    {error && <p role="alert">{error === "unsupported_format"
      ? (vi ? "Hãy chọn ảnh JPEG hoặc PNG hợp lệ." : "Choose a valid JPEG or PNG photo.")
      : error === "file_too_large"
        ? (vi ? "Ảnh quá lớn, tối đa 4 MiB." : "Photo too large, 4 MiB max.")
        : error === "ai_unavailable"
          ? (vi ? "Hiện không thể đọc nhãn." : "Label scanning is unavailable right now.")
          : (vi ? "Có lỗi, hãy thử lại." : "Something went wrong. Try again.")}</p>}

    {result && !result.found && <div role="alert">
      <p>{result.message === "unreadable"
        ? (vi ? "Không đọc được nhãn trong ảnh. Hãy thử chụp rõ hơn hoặc chọn ảnh khác." : "Could not read the label. Try a clearer photo.")
        : (vi ? "Không tìm thấy sản phẩm này trong cửa hàng." : "This product was not found in the shop.")}</p>
    </div>}

    {result?.found && result.slug && result.section && <div>
      <Button render={<Link to={`/${result.section}/${encodeURIComponent(result.slug)}`} />}>
        {vi ? "Xem sản phẩm" : "View product"}
      </Button>
    </div>}
    </div>
    <p><button className="button-line" type="button" popoverTarget="search-bar">
      <Search aria-hidden /> {vi ? "Tìm bằng chữ" : "Search by text"}
    </button></p>
  </section>;
}
