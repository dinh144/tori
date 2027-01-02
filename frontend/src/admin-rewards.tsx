import { useState, type FormEvent } from "react";
import type { Locale } from "./api";
import { Badge } from "./components/ui/badge";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { RewardRules, type RewardTerms } from "./rewards";
import { request, RequestError, useAdminData } from "./staff-request";
import { ErrorState, Loading, PageHeader, WaitButton } from "./states";
import { saved } from "./staff-saved";
import "./admin-rewards.css";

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

type Field = (typeof fields)[number][0];

const groups: { title: [string, string]; note?: [string, string]; names: Field[] }[] = [
  { title: ["Tích điểm", "Earn points"], note: ["Chỉ tính trên tiền hàng, không tính phí giao hàng hay dịch vụ xưởng.", "Counts goods only, not delivery fees or workshop services."], names: ["earn_vnd"] },
  { title: ["Dùng điểm", "Redeem points"], names: ["redeem_vnd", "min_points", "max_percent", "max_vnd"] },
  { title: ["Hạn dùng", "Expiry"], note: ["Khách chỉ dùng được điểm mới tích khi đã hết hạn đổi ý trả hàng và không còn yêu cầu trả hàng đang mở. Số ngày có hạn tính từ lúc đó.", "New points can be used only after the change-of-mind return period ends and no return request is open. The days until expiry start then."], names: ["expires_days"] },
];

const isOn = (rule: Rule | undefined): rule is Rule & RewardTerms => rule?.earn_vnd != null;

export function AdminRewards({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const path = "/admin/reward-rules";
  const { data, error, setData } = useAdminData<Rule[]>(path);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [wide] = useState(() => matchMedia("(width >= 64em)").matches);
  const current = data?.[0];

  async function reload() {
    try {
      setData(await request<Rule[]>(path));
    } catch { /* The page already says that loading failed. */ }
  }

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
        setMessage(vi ? "Không thể lưu quy tắc. Kiểm tra phiên bản hiện tại." : "Could not save the rules. Check the current version.");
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

  const on = isOn(current);
  return <section className="rewards">
    <PageHeader title={vi ? "Điểm thưởng" : "Rewards"} />
    {error ? <ErrorState title={vi ? "Không thể tải quy tắc." : "Could not load rules."} action={<Button type="button" variant="outline" onClick={() => void reload()}>{vi ? "Thử lại" : "Retry"}</Button>} /> : !data ? <Loading locale={locale} /> : <>
      <section className="admin-panel rewards-state" aria-label={vi ? "Trạng thái" : "Status"}>
        <div>
          <p><Badge variant={on ? "success" : "secondary"}>{on ? vi ? "Đang bật" : "Enabled" : vi ? "Đang tắt" : "Disabled"}</Badge></p>
          <small>{current ? `${vi ? "Phiên bản" : "Version"} ${current.revision}` : vi ? "Chưa có phiên bản điểm thưởng" : "No rewards version yet"}</small>
        </div>
        {on && <><RewardRules terms={current} locale={locale} />
          <div><WaitButton type="button" variant="outline" busy={busy} error={message} onClick={() => void publish({})}>{vi ? "Tắt điểm thưởng" : "Turn off rewards"}</WaitButton></div></>}
      </section>
      <div className="rewards rewards-columns">
        <form key={current?.revision} onSubmit={submit} className="admin-panel rewards-form">
          {groups.map(({ title, note, names }) => <fieldset key={title[1]}>
            <legend>{title[vi ? 0 : 1]}</legend>
            {note && <small>{note[vi ? 0 : 1]}</small>}
            {fields.filter(([name]) => names.includes(name)).map(([name, launch, max, labelVi, labelEn]) => <label key={name}>{vi ? labelVi : labelEn}
              <Input name={name} type="number" min="1" max={max} defaultValue={current?.[name] ?? launch} required /></label>)}
          </fieldset>)}
          <div className="rewards-submit">
            <p>{vi ? "Thay đổi chỉ áp dụng cho báo giá mới. Đơn đã đặt giữ quy tắc cũ." : "Changes apply to new quotes only. Placed orders keep their terms."}</p>
            <WaitButton type="submit" busy={busy} error={message}>{on ? vi ? "Áp dụng phiên bản mới" : "Publish new version" : vi ? "Bật điểm thưởng" : "Turn on rewards"}</WaitButton>
          </div>
        </form>
        {data.length > 0 && <details className="admin-panel rewards-history" open={wide}><summary>{vi ? "Lịch sử phiên bản" : "Version history"}</summary><ul>
          {data.map((rule) => <li key={rule.revision}><strong>{vi ? "Phiên bản" : "Version"} {rule.revision}</strong>{isOn(rule) ? <RewardRules terms={rule} locale={locale} /> : vi ? ": Tắt" : ": Off"}</li>)}
        </ul></details>}
        {!on && <p className="notice" data-tone="info">{vi ? "Điểm thưởng chưa bật nên các ưu đãi bên dưới không chạy." : "Rewards are off, so the offers below do not run."}</p>}
      </div>
    </>}
  </section>;
}
