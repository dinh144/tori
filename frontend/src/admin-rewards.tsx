import { useState, type FormEvent } from "react";
import type { Locale } from "./api";
import { Input } from "./components/ui/input";
import { RewardRules, type RewardTerms } from "./rewards";
import { request, RequestError, useAdminData } from "./staff-request";
import { Loading, WaitButton } from "./states";
import { saved } from "./staff-saved";

type Rule = { revision: number } & { [Term in keyof RewardTerms]: number | null };

// The owner's launch terms fill the form; nothing applies until an administrator publishes them.
const fields = [
  ["earn_vnd", 1_000, 2147483647, "Số tiền đã trả để tích 1 điểm (đồng)", "VND paid to earn one point"],
  ["redeem_vnd", 10, 2147483647, "Giá trị của 1 điểm khi dùng (đồng)", "VND off per point"],
  ["min_points", 500, 2147483647, "Số điểm ít nhất mỗi lần dùng", "Fewest points per use"],
  ["max_percent", 10, 100, "Giảm tối đa theo tiền hàng (%)", "Highest share of the goods (%)"],
  ["max_vnd", 500_000, 2147483647, "Giảm tối đa mỗi đơn (đồng)", "Highest reduction per order (VND)"],
  ["expires_days", 365, 3650, "Số ngày điểm có hạn", "Days until points expire"],
] as const;

const isOn = (rule: Rule | undefined): rule is Rule & RewardTerms => rule?.earn_vnd != null;

export function AdminRewards({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const path = "/admin/reward-rules";
  const { data, error, setData } = useAdminData<Rule[]>(path);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const current = data?.[0];

  async function publish(terms: Partial<RewardTerms>) {
    if (!data || busy) return;
    setBusy(true);
    setMessage("");
    try {
      const rule = await request<Rule>(path, {
        method: "POST", body: JSON.stringify({ revision: current?.revision ?? 0, ...terms }),
      });
      setData([rule, ...data]);
      saved(vi ? "Đã lưu phiên bản mới." : "New version saved.");
    } catch (failure) {
      if (failure instanceof RequestError && failure.status === 409) {
        setMessage(vi ? "Quy tắc đã thay đổi. Hãy tải lại trang." : "The rule changed. Reload the page.");
      } else if (failure instanceof RequestError && failure.status === 422) {
        setMessage(vi ? "Chưa lưu: mức ưu đãi quá cao. Giảm tối đa 50% tiền hàng, và giá trị 1 điểm không quá 10% số tiền để tích 1 điểm." : "Not saved: these terms give back too much. The highest share is 50% of the goods, and a point may be worth at most 10% of the amount that earns it.");
      } else {
        setMessage(vi ? "Không thể lưu quy tắc." : "Could not save the rule.");
      }
    } finally {
      setBusy(false);
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = new FormData(event.currentTarget);
    void publish(Object.fromEntries(fields.map(([name]) => [name, Number(values.get(name))])));
  }

  return <section className="staff-list">
    <h1>{vi ? "Điểm thưởng" : "Rewards"}</h1>
    {error ? <p role="alert">{vi ? "Không thể tải quy tắc." : "Could not load rules."}</p> : !data ? <Loading locale={locale} /> : <>
      <p>{isOn(current) ? vi ? "Đang bật" : "Enabled" : vi ? "Đang tắt" : "Disabled"}</p>
      <p>{vi ? "Điểm chỉ tính trên tiền hàng, không tính phí giao hàng hay dịch vụ xưởng. Khách chỉ dùng được điểm mới tích khi đã hết hạn đổi ý trả hàng và không còn yêu cầu trả hàng đang mở; số ngày có hạn tính từ lúc đó. Thay đổi chỉ áp dụng cho báo giá mới; đơn đã đặt giữ quy tắc cũ." : "Points count goods only, not delivery fees or workshop services. New points can be used only after the change-of-mind return period ends and no return request is open; the days until expiry start then. Changes apply to new quotes only; placed orders keep their terms."}</p>
      <form key={current?.revision} onSubmit={submit} className="staff-actions">
        {fields.map(([name, launch, max, labelVi, labelEn]) => <label key={name}>{vi ? labelVi : labelEn}
          <Input name={name} type="number" min="1" max={max} defaultValue={current?.[name] ?? launch} required /></label>)}
        <WaitButton type="submit" busy={busy} error={message}>{isOn(current) ? vi ? "Lưu phiên bản mới" : "Publish new version" : vi ? "Bật điểm thưởng" : "Turn on rewards"}</WaitButton>
        {isOn(current) && <WaitButton type="button" variant="outline" busy={busy} error={message} onClick={() => void publish({})}>{vi ? "Tắt điểm thưởng" : "Turn off rewards"}</WaitButton>}
      </form>
      {data.length > 0 && <><h2>{vi ? "Lịch sử phiên bản" : "Version history"}</h2><ul>
        {data.map((rule) => <li key={rule.revision}>{vi ? "Phiên bản" : "Version"} {rule.revision}{isOn(rule) ? <RewardRules terms={rule} locale={locale} /> : vi ? ": Tắt" : ": Off"}</li>)}
      </ul></>}
    </>}
  </section>;
}
