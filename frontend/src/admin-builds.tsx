import { useState, type FormEvent } from "react";
import type { Locale } from "./api";
import { Input } from "./components/ui/input";
import { BuildBody, buildState, type Build } from "./launch-builds";
import { request, RequestError, useAdminData } from "./staff-request";
import { saved } from "./staff-saved";
import { Loading, Nothing, WaitButton } from "./states";

export function AdminBuilds({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const { data, error, setData } = useAdminData<Build[]>("/staff/launch/builds");
  const [busy, setBusy] = useState("");
  const [failed, setFailed] = useState<{ key: string; changed: boolean }>();

  async function review(build: Build, reason: string | null) {
    if (!data || busy) return;
    const approved = reason === null;
    setBusy(build.id + approved);
    setFailed(undefined);
    try {
      await request(`/staff/launch/builds/${build.id}`, { method: "PATCH", body: JSON.stringify({ state: build.state, approved, reason }) });
      setData(data.map((one) => one.id === build.id ? { ...one, state: approved ? "approved" : "rejected", reason } : one));
      saved(approved ? vi ? "Đã duyệt xe." : "Bike approved." : vi ? "Đã từ chối xe." : "Bike refused.");
    } catch (failure) {
      setFailed({ key: build.id + approved, changed: failure instanceof RequestError && failure.code === "build_changed" });
    } finally {
      setBusy("");
    }
  }
  const problem = (key: string) => failed?.key !== key ? undefined
    : failed.changed ? vi ? "Chưa lưu được. Nhân viên khác vừa duyệt hoặc từ chối xe này, hãy tải lại trang." : "Could not save. Another staff member just approved or refused this bike, so reload the page."
    : vi ? "Chưa lưu được. Khách có thể đã gỡ xe này, hãy tải lại trang." : "Could not save. The customer may have removed this bike, so reload the page.";

  return <section className="staff-list">
    <h1>{vi ? "Xe của khách" : "Customer builds"}</h1>
    <p>{vi ? "Xe chỉ hiện ở trang Bình chọn sau khi được duyệt. Khách đọc được lý do từ chối." : "A bike shows on the voting page only after approval. The customer reads the reason for a refusal."}</p>
    {error ? <p role="alert">{vi ? "Không tải được danh sách." : "Could not load the list."}</p> : !data ? <Loading locale={locale} />
      : !data.length ? <Nothing next={vi ? "Xe hiện ở đây khi khách gửi." : "Bikes appear here once customers send them."}>{vi ? "Chưa có xe nào." : "No bikes yet."}</Nothing>
      : <ul className="catalogue cards" aria-label={vi ? "Xe khách gửi" : "Bikes customers sent"}>{data.map((build) => <li className="card" key={build.id}>
        <span className="eyebrow">{buildState(build, locale)}</span>
        <BuildBody build={build} locale={locale} />
        {build.reason && <p>{vi ? "Lý do: " : "Reason: "}{build.reason}</p>}
        {build.state !== "approved" && <WaitButton busy={busy === build.id + true} disabled={!!busy} error={problem(build.id + true)} aria-label={`${vi ? "Duyệt" : "Approve"}: ${build.name}`} onClick={() => void review(build, null)}>{vi ? "Duyệt" : "Approve"}</WaitButton>}
        {build.state !== "rejected" && <details><summary>{vi ? "Từ chối" : "Refuse"}</summary>
          <form className="staff-actions" onSubmit={(event: FormEvent<HTMLFormElement>) => { event.preventDefault(); void review(build, String(new FormData(event.currentTarget).get("reason")).trim()); }}>
            <label>{vi ? "Lý do" : "Reason"}<Input name="reason" required maxLength={500} /></label>
            <WaitButton type="submit" variant="outline" busy={busy === build.id + false} disabled={!!busy} error={problem(build.id + false)}>{vi ? "Từ chối xe" : "Refuse bike"}</WaitButton>
          </form></details>}
      </li>)}</ul>}
  </section>;
}
