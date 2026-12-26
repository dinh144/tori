import { useRef, useState } from "react";
import type { FormEvent } from "react";
import { Link } from "react-router";
import { formatPrice, type Locale } from "./api";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { Label } from "./components/ui/label";
import { NativeSelect, NativeSelectOption } from "./components/ui/native-select";
import { NoNamesHint } from "./no-names-hint";
import { request, RequestError } from "./staff-request";
import { saved } from "./staff-saved";
import { WaitButton } from "./states";
import { optionText } from "./variant-choices";
import { day } from "./warranty";

export type CounterFacts = { sold_at: string; received_minor: number; return_units: { unit_id: string; cutoff_at: string; change_of_mind: boolean }[] };
type Unit = { id: string; name: string; sku: string; size: string | null; finish: string | null };

const problems: Record<string, { vi: string; en: string }> = {
  return_already_requested: { vi: "Món này đã có yêu cầu trả hàng.", en: "This item already has a return request." },
  return_window_unavailable: { vi: "Đã quá hạn trả hàng vì đổi ý.", en: "The time to return it for a change of mind has passed." },
  warranty_already_requested: { vi: "Món này đã có yêu cầu bảo hành đang mở.", en: "This item already has an open warranty request." },
  warranty_unavailable: { vi: "Món này không còn được yêu cầu bảo hành.", en: "Warranty can no longer be requested for this item." },
};

/** A buyer at the desk may have left no email, so staff ask for a return or the warranty in their place. */
export function CounterAftercare({ locale, repair, path, facts, units, reload }: { repair: boolean; locale: Locale; path: string; facts: CounterFacts; units: Unit[]; reload: () => Promise<void> }) {
  const vi = locale === "vi";
  const open = units.filter((unit) => facts.return_units.some((row) => row.unit_id === unit.id));
  const [chosen, setChosen] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  // The same request keeps its key, so one sent twice counts once.
  const attempt = useRef({ body: "", key: "" });
  const unit = facts.return_units.find((row) => row.unit_id === chosen);

  async function ask(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const { issue, words } = Object.fromEntries(new FormData(form)) as Record<string, string>;
    const warranty = issue === "warranty";
    const body = JSON.stringify(warranty ? { unit_id: chosen, fault: words } : { unit_ids: [chosen], issue, reason: words });
    if (attempt.current.body !== body) attempt.current = { body, key: crypto.randomUUID() };
    setBusy(true);
    setProblem("");
    try {
      await request(`${path}/${warranty ? "warranty-requests" : "returns"}`, { method: "POST", body, headers: { "Idempotency-Key": attempt.current.key } });
      saved(vi ? "Đã ghi yêu cầu." : "The request is recorded.");
      form.reset();
      setChosen("");
      await reload().catch(() => {});
    } catch (failure) {
      setProblem((failure instanceof RequestError && problems[failure.code ?? ""]?.[locale]) || (vi ? "Chưa ghi nhận được. Hãy thử lại." : "This was not recorded. Try again."));
    } finally {
      setBusy(false);
    }
  }

  return <section className="admin-panel" aria-labelledby="counter-sale">
    <h2 id="counter-sale">{repair ? vi ? "Thu tiền sửa xe" : "Repair payment" : vi ? "Bán tại quầy" : "Counter sale"}</h2>
    <p>{day(facts.sold_at, locale)} · {vi ? "khách đưa" : "received"} {formatPrice(facts.received_minor, locale, "VND")}</p>
    <div className="staff-actions"><Button variant="outline" render={<Link to={`${path}/receipt`} />}>{vi ? "Xem và in phiếu" : "View and print receipt"}</Button></div>
    {!!open.length && <form className="staff-actions" onSubmit={(event) => void ask(event)}>
      <h3 className="basis-full">{vi ? "Khách mang hàng quay lại" : "The customer brings an item back"}</h3>
      <Label>{vi ? "Món hàng" : "Item"}<NativeSelect required value={chosen} onChange={(event) => setChosen(event.target.value)}>
        <NativeSelectOption value="" disabled>{vi ? "Chọn một món" : "Choose an item"}</NativeSelectOption>
        {open.map((row, index) => <NativeSelectOption key={row.id} value={row.id}>{[`${index + 1}. ${row.name}`, optionText({ size: row.size ?? "", finish: row.finish ?? "" }, locale)].filter(Boolean).join(" · ")}</NativeSelectOption>)}
      </NativeSelect></Label>
      <Label>{vi ? "Khách muốn" : "The customer wants"}<NativeSelect name="issue" required defaultValue="">
        <NativeSelectOption value="" disabled>{vi ? "Chọn một mục" : "Choose an option"}</NativeSelectOption>
        {unit?.change_of_mind !== false && <NativeSelectOption value="change_of_mind">{vi ? "Trả hàng vì đổi ý" : "Return, changed their mind"}</NativeSelectOption>}
        <NativeSelectOption value="faulty">{vi ? "Trả hàng vì có lỗi" : "Return, faulty"}</NativeSelectOption>
        <NativeSelectOption value="wrong">{vi ? "Trả hàng vì sai sản phẩm" : "Return, wrong item"}</NativeSelectOption>
        <NativeSelectOption value="wrong_fit">{vi ? "Trả hàng vì không vừa" : "Return, does not fit"}</NativeSelectOption>
        <NativeSelectOption value="warranty">{vi ? "Bảo hành" : "Warranty"}</NativeSelectOption>
      </NativeSelect></Label>
      <Label className="grow">{vi ? "Mô tả" : "Description"}<Input name="words" required maxLength={1000} pattern=".*\S.*" aria-describedby="counter-words-hint" /></Label>
      <WaitButton type="submit" busy={busy} error={problem}>{vi ? "Ghi yêu cầu" : "Record request"}</WaitButton>
      <div className="basis-full"><NoNamesHint id="counter-words-hint" locale={locale} /></div>
    </form>}
  </section>;
}
