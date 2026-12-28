import { useEffect, useRef, useState } from "react";
import type { Locale } from "./api";
import { Button } from "./components/ui/button";
import { request, RequestError } from "./staff-request";
import { WaitButton } from "./states";

const reasons: Record<string, [vi: string, en: string]> = {
  no_model: ["AI chưa được cài.", "AI is not set up."],
  disabled: ["AI đang tắt.", "AI is switched off."],
  budget: ["Đã hết mức chi cho AI.", "The AI spending cap is reached."],
  turn_limit: ["Bạn đã dùng hết lượt soạn nháp hôm nay.", "You have used up today's drafts."],
  address_limit: ["Mạng này đã dùng hết lượt AI hôm nay.", "This network has used up today's AI turns."],
  no_specs: ["Sản phẩm chưa có thông số nào được lưu nên không có gì để dựa vào.", "No specifications are stored for this product, so there is nothing to write from."],
  unfounded: ["AI không viết được câu nào khớp với dữ liệu đã lưu.", "AI wrote nothing that matches the stored data."],
  promised: ["AI chỉ viết câu hứa hẹn thay cửa hàng nên đã bỏ hết.", "AI only wrote promises on behalf of the shop, so nothing was kept."],
  thread_closed: ["Cuộc trò chuyện đã kết thúc.", "The conversation has ended."],
};

type Props<T> = {
  locale: Locale; path: string; body?: object; label: string; disabled?: boolean;
  /** Puts the answer on the page. What it returns takes a draft away again and brings back what stood there. */
  use: (answer: T) => (() => void) | void;
};

/** Asks for a draft. It only fills in: a person still reads, changes, and saves or sends. */
export function DraftButton<T extends { left_out: number; promises?: number }>({ locale, path, body, label, disabled, use }: Props<T>) {
  const vi = locale === "vi";
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState("");
  const [done, setDone] = useState<{ left: number; promises: number; undo?: () => void }>();
  const asking = useRef<AbortController>(null);
  useEffect(() => () => asking.current?.abort(), []);

  async function ask() {
    const controller = asking.current = new AbortController();
    setBusy(true);
    setFailed("");
    try {
      const answer = await request<T>(path, { method: "POST", body: body && JSON.stringify(body), signal: controller.signal });
      if (controller.signal.aborted) return;
      const promises = answer.promises ?? 0;
      setDone({ left: answer.left_out - promises, promises, undo: use(answer) ?? undefined });
    } catch (error) {
      if (controller.signal.aborted) return;
      const known = error instanceof RequestError && (error.status === 429
        ? (vi ? "Bạn hỏi quá nhanh. Đợi một phút rồi thử lại." : "Too many requests. Wait a minute and try again.")
        : reasons[error.code ?? ""]?.[vi ? 0 : 1]);
      setFailed(`${known || (vi ? "AI không trả lời được lúc này." : "AI cannot answer right now.")} ${vi ? "Bạn vẫn làm bằng tay như thường." : "You can go on by hand as usual."}`);
    }
    setBusy(false);
  }

  return <div className="flex flex-wrap items-center gap-2">
    <WaitButton type="button" variant="outline" busy={busy} disabled={disabled} onClick={() => void ask()}>{label}</WaitButton>
    {done?.undo && <Button type="button" variant="ghost" disabled={busy} onClick={() => { done.undo?.(); setDone(undefined); }}>{vi ? "Bỏ bản nháp" : "Discard draft"}</Button>}
    {failed && <p role="alert" className="basis-full">{failed}</p>}
    {done && <p role="status" className="basis-full text-sm">
      {done.undo && <strong>{vi ? "Bản nháp do AI soạn, chưa gửi hay lưu. Đọc và sửa trước khi dùng. " : "Draft written by AI, not sent or saved. Read and correct it before you use it. "}</strong>}
      {done.left > 0 && (vi ? `Đã bỏ ${done.left} câu không khớp dữ liệu.` : `${done.left} ${done.left === 1 ? "sentence" : "sentences"} left out for not matching the data.`)}
      {done.left > 0 && done.promises > 0 && " "}
      {done.promises > 0 && (vi ? `Đã bỏ ${done.promises} câu hứa hẹn thay cửa hàng.` : `${done.promises} ${done.promises === 1 ? "sentence" : "sentences"} left out for making a promise on behalf of the shop.`)}
    </p>}
  </div>;
}
