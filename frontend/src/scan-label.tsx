import { Camera, Search } from "lucide-react";
import { useRef, useState } from "react";
import { Link } from "react-router";
import type { Locale } from "./api";
import { Button } from "./components/ui/button";
import { WaitButton } from "./states";
import { requestError, RequestError } from "./staff-request";

type Result = { found: boolean; slug?: string; name?: string; message?: string };

export function ScanLabel({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const input = useRef<HTMLInputElement>(null);
  const [preview, setPreview] = useState<string>();
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<Result>();
  const [error, setError] = useState("");

  function pick(files: FileList | null) {
    const file = files?.[0];
    if (!file) return;
    setPreview(URL.createObjectURL(file));
    setResult(undefined);
    setError("");
    send(file);
  }

  async function send(file: File) {
    setBusy(true);
    setError("");
    try {
      const response = await fetch("/api/scan-label", {
        method: "POST",
        headers: { "Content-Type": file.type },
        body: file,
      });
      if (!response.ok) throw await requestError(response);
      const answer: Result = await response.json();
      setResult(answer);
    } catch (reason) {
      if (reason instanceof RequestError) {
        const code = reason.code;
        if (code === "unsupported_format") setError(vi ? "Chỉ hỗ trợ ảnh JPEG hoặc PNG." : "Only JPEG or PNG photos are supported.");
        else if (code === "file_too_large") setError(vi ? "Ảnh quá lớn, tối đa 8 MB." : "Photo too large, 8 MB max.");
        else if (code === "ai_unavailable") setError(vi ? "Trợ lý AI đang tắt." : "The AI assistant is off.");
        else setError(vi ? "Có lỗi, hãy thử lại." : "Something went wrong. Try again.");
      } else {
        setError(vi ? "Có lỗi, hãy thử lại." : "Something went wrong. Try again.");
      }
    }
    setBusy(false);
  }

  return <main className="scan-label">
    <h1>{vi ? "Chụp nhãn tìm sản phẩm" : "Scan a label to find a product"}</h1>
    <p>{vi ? "Chụp ảnh nhãn, mã vạch hoặc hộp sản phẩm. Ảnh không được lưu lại." : "Take a photo of the label, barcode or box. The photo is not saved."}</p>

    <div className="scan-actions">
      <Button onClick={() => input.current?.click()}>
        <Camera aria-hidden /> {vi ? "Chụp ảnh hoặc chọn từ thư viện" : "Take a photo or choose one"}
      </Button>
      <input ref={input} type="file" accept="image/jpeg,image/png" capture="environment" hidden
        onChange={(e) => pick(e.target.files)} />
    </div>

    {preview && <img src={preview} alt={vi ? "Ảnh đã chọn" : "Chosen photo"} className="scan-preview" />}

    {busy && <p aria-busy="true">{vi ? "Đang đọc nhãn…" : "Reading the label…"}</p>}

    {error && <p role="alert">{error}</p>}

    {result && !result.found && <div role="alert">
      <p>{result.message === "unreadable"
        ? (vi ? "Không đọc được nhãn trong ảnh. Hãy thử chụp rõ hơn hoặc chọn ảnh khác." : "Could not read the label. Try a clearer photo.")
        : (vi ? "Không tìm thấy sản phẩm này trong cửa hàng." : "This product was not found in the shop.")}</p>
      <p><Link to="/bikes"><Search aria-hidden /> {vi ? "Tìm bằng chữ" : "Search by text"}</Link></p>
    </div>}

    {result?.found && result.slug && <div>
      <p>{vi ? "Tìm thấy:" : "Found:"} <strong>{result.name}</strong></p>
      <Button render={<Link to={`/bikes/${result.slug}`} />}>
        {vi ? "Xem sản phẩm" : "View product"}
      </Button>
    </div>}
  </main>;
}
