import { useEffect, useState } from "react";
import { Link } from "react-router";
import type { Locale } from "./api";
import { Button } from "./components/ui/button";
import { Progress, ProgressLabel } from "./components/ui/progress";
import { EmptySection } from "./launch-empty";
import { Poster } from "./media";
import { request, RequestError, useAdminData } from "./staff-request";
import { CardShapes, ErrorState, WaitButton } from "./states";

export type VoteState = "draft" | "open" | "ended" | "stocked" | "declined";
export type VoteItem = {
  id: string; name_vi: string; name_en: string; intro_vi: string; intro_en: string; state: VoteState; votes: number; goal: number;
  photo_url: string | null; closes_at: string | null; reason_vi: string | null; reason_en: string | null;
};
type MyVotes = { verified: boolean; items: string[] };

export function voteState({ state, closes_at }: VoteItem, locale: Locale): string {
  const vi = locale === "vi";
  if (state === "open") {
    const end = new Date(closes_at!).toLocaleString(vi ? "vi-VN" : "en-US", { day: "numeric", month: vi ? "numeric" : "short", hour: "2-digit", minute: "2-digit", timeZone: "Asia/Ho_Chi_Minh" });
    return vi ? `Bầu đến ${end}` : `Vote until ${end}`;
  }
  return {
    draft: vi ? "Bản nháp" : "Draft", ended: vi ? "Đã hết giờ bầu, Tori đang xem xét" : "Voting has ended, Tori is deciding",
    stocked: vi ? "Tori nhập món này" : "Tori will stock this", declined: vi ? "Tori không nhập được" : "Tori could not get this",
  }[state];
}

export function VotePhoto({ item, locale }: { item: VoteItem; locale: Locale }) {
  return item.photo_url ? <Poster path={item.photo_url} name="" locale={locale} /> : null;
}

export function VoteCount({ item, locale }: { item: VoteItem; locale: Locale }) {
  const text = `${item.votes}/${item.goal} ${locale === "vi" ? "phiếu" : "votes"}`;
  return <Progress className="mb-3" value={Math.min(item.votes, item.goal)} max={item.goal} getAriaValueText={() => text}><ProgressLabel>{text}</ProgressLabel></Progress>;
}

export function LaunchVotes({ locale }: { locale: Locale }) {
  const vi = locale === "vi";
  const [attempt, setAttempt] = useState(0);
  const { data: items, setData, error } = useAdminData<VoteItem[]>(attempt ? `/launch/items?v=${attempt}` : "/launch/items");
  // null: nobody is signed in who can vote. undefined: not known yet.
  const [mine, setMine] = useState<MyVotes | null>();
  const [busy, setBusy] = useState("");
  const [problem, setProblem] = useState<{ id: string; text: string }>();
  useEffect(() => {
    const controller = new AbortController();
    void request<MyVotes | null>("/me/launch-votes", { signal: controller.signal }).then(setMine, () => {
      if (!controller.signal.aborted) setMine(null);
    });
    return () => controller.abort();
  }, []);

  async function change(item: VoteItem, voted: boolean) {
    if (!items || !mine || busy) return;
    setBusy(item.id);
    setProblem(undefined);
    try {
      const { votes } = await request<{ votes: number }>(`/launch/items/${item.id}/vote`, { method: voted ? "DELETE" : "PUT" });
      setData(items.map((one) => one.id === item.id ? { ...one, votes } : one));
      setMine({ ...mine, items: voted ? mine.items.filter((id) => id !== item.id) : [...mine.items, item.id] });
    } catch (failure) {
      const code = failure instanceof RequestError ? failure.code : undefined;
      if (failure instanceof RequestError && failure.status === 401) setMine(null);
      setProblem({ id: item.id, text: code === "voting_closed" ? vi ? "Mục này đã đóng. Hãy tải lại trang." : "Voting has closed. Reload the page."
        : vi ? "Chưa lưu được. Hãy thử lại." : "Could not save. Try again." });
    } finally {
      setBusy("");
    }
  }

  if (error) return <ErrorState title={vi ? "Không tải được bình chọn" : "Couldn’t load ballot"}
    action={<Button onClick={() => setAttempt(value => value + 1)}>{vi ? "Thử lại" : "Try again"}</Button>} />;
  if (!items) return <>
    <p role="status" className="sr-only">{vi ? "Đang tải bình chọn…" : "Loading ballot…"}</p>
    <CardShapes count={3} />
  </>;
  if (!items.length) return <EmptySection section="products" locale={locale} />;
  const open = items.some((item) => item.state === "open");
  return <>
    {open && mine === null && <p className="notice" data-tone="info"><Link to="/account/login">{vi ? "Đăng nhập tài khoản khách hàng để bầu" : "Sign in with a customer account to vote"}</Link></p>}
    {open && mine && !mine.verified && <p className="notice" data-tone="info">
      {vi ? "Bạn cần xác minh email trước khi bầu. " : "Verify your email before you vote. "}
      <Link to="/account/forgot">{vi ? "Nhận thư đặt lại mật khẩu để xác minh" : "Get a password reset email to verify it"}</Link>
    </p>}
    <ul className="catalogue cards launch-cards" aria-label={vi ? "Danh sách bình chọn" : "Ballot"}>
      {items.map((item) => {
        const voted = !!mine?.items.includes(item.id);
        const name = item[`name_${locale}`];
        const action = voted ? vi ? "Rút phiếu" : "Withdraw vote" : vi ? "Bình chọn" : "Vote";
        return <li className="card bike-card" key={item.id}>
          <VotePhoto item={item} locale={locale} />
          <span className="eyebrow">{voteState(item, locale)}</span>
          <h2>{name}</h2>
          <p>{item[`intro_${locale}`]}</p>
          {item.state === "declined" && <p>{vi ? "Lý do: " : "Reason: "}{item[`reason_${locale}`]}</p>}
          <VoteCount item={item} locale={locale} />
          {item.state === "open" && <div className="card-actions">
            <WaitButton variant={voted ? "outline" : "default"} busy={busy === item.id} disabled={!!busy || !mine?.verified} aria-label={`${action}: ${name}`}
              error={problem?.id === item.id ? problem.text : undefined} onClick={() => void change(item, voted)}>{action}</WaitButton>
          </div>}
        </li>;
      })}
    </ul>
  </>;
}
