import { useEffect, useState } from "react";
import { Link } from "react-router";
import { formatPrice, shopRequest } from "./api";
import type { Locale } from "./api";
import { PersonalOffer, type OffersState } from "./point-offers";

export type RewardTerms = { earn_vnd: number; redeem_vnd: number; min_points: number; max_percent: number; max_vnd: number; expires_days: number };
export type Wallet = {
  balance: number;
  terms: RewardTerms | null;
  waiting: { points: number; usable_at: string | null }[];
  next_expiry: { points: number; expires_at: string } | null;
  entries: { kind: "earn" | "redeem" | "restore" | "reverse" | "expire"; points: number; order_id: string | null; created_at: string; offer: boolean }[];
};

const kinds = {
  earn: ["Tích điểm từ đơn hàng", "Earned from an order"],
  redeem: ["Dùng cho đơn hàng", "Used on an order"],
  restore: ["Trả lại điểm đã dùng", "Used points given back"],
  reverse: ["Thu lại điểm do trả hàng", "Taken back after a return"],
  expire: ["Hết hạn", "Expired"],
};

const offerKinds: Partial<typeof kinds> = {
  earn: ["Điểm từ ưu đãi cá nhân", "Points from a personal offer"],
  reverse: ["Thu lại điểm ưu đãi do trả hàng", "Offer points taken back after a return"],
};

export function rewardNumber(value: number, locale: Locale) {
  return new Intl.NumberFormat(locale === "vi" ? "vi-VN" : "en-US").format(value);
}

function day(value: string, locale: Locale) {
  return new Intl.DateTimeFormat(locale === "vi" ? "vi-VN" : "en-US", { dateStyle: "medium", timeZone: "Asia/Ho_Chi_Minh" }).format(new Date(value));
}

export function WaitingPoints({ wallet, locale }: { wallet: Wallet; locale: Locale }) {
  const vi = locale === "vi";
  const date = (value: string) => new Intl.DateTimeFormat(vi ? "vi-VN" : "en-US", { day: "numeric", month: vi ? "numeric" : "short", timeZone: "Asia/Ho_Chi_Minh" }).format(new Date(value));
  return wallet.waiting.map(({ points, usable_at }, index) => <p key={index}>{rewardNumber(points, locale)} {usable_at
    ? vi ? `điểm đang chờ, dùng được từ ${date(usable_at)}` : `points waiting, usable from ${date(usable_at)}`
    : vi ? "điểm đang chờ, dùng được sau khi yêu cầu trả hàng được xử lý xong" : "points waiting until your return request is settled"}</p>);
}

export function RewardRules({ terms, locale }: { terms: RewardTerms; locale: Locale }) {
  const vnd = (amount: number) => formatPrice(amount, locale, "VND");
  const number = (value: number) => rewardNumber(value, locale);
  return <p>{locale === "vi"
    ? `Mỗi ${vnd(terms.earn_vnd)} tiền hàng đã trả được 1 điểm khi đơn hoàn tất. 1 điểm giảm ${vnd(terms.redeem_vnd)}. Mỗi lần dùng từ ${number(terms.min_points)} điểm, tối đa ${terms.max_percent}% tiền hàng và không quá ${vnd(terms.max_vnd)}. Điểm mới tích dùng được khi hết hạn đổi ý trả hàng và có hạn ${number(terms.expires_days)} ngày từ lúc đó. Điểm không dùng cùng mã giảm giá, không đổi thành tiền. Trả hàng thì điểm đã tích từ món đó bị thu lại.`
    : `Every ${vnd(terms.earn_vnd)} paid for goods earns 1 point when the order is finished. 1 point takes off ${vnd(terms.redeem_vnd)}. Use at least ${number(terms.min_points)} points at a time, up to ${terms.max_percent}% of the goods and no more than ${vnd(terms.max_vnd)}. New points can be used once the change-of-mind return period ends, and last ${number(terms.expires_days)} days from then. Points do not combine with discount codes and are never paid out as money. Returning an item takes back the points it earned.`}</p>;
}

export function RewardWallet({ offers, locale }: { offers: OffersState["offers"]; locale: Locale }) {
  const vi = locale === "vi";
  const [wallet, setWallet] = useState<Wallet>();
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let active = true;
    void shopRequest<Wallet>("/me/rewards").then((loaded) => { if (active) setWallet(loaded); }, () => { if (active) setFailed(true); });
    return () => { active = false; };
  }, []);
  if (failed) return <p role="alert">{vi ? "Không thể tải điểm thưởng." : "Could not load your points."}</p>;
  // Nothing to explain while the programme is off and the customer has no points.
  if (!wallet || (!wallet.terms && !wallet.entries.length)) return null;
  return <>
    <h2>{vi ? "Điểm thưởng" : "Reward points"}</h2>
    <p>{vi ? "Số dư" : "Balance"}: <strong>{rewardNumber(wallet.balance, locale)}</strong></p>
    <WaitingPoints wallet={wallet} locale={locale} />
    {wallet.balance < 0 && <p>{vi ? "Số dư âm vì bạn đã dùng điểm của món hàng đã trả. Điểm tích sau này sẽ bù vào phần này." : "The balance is negative because points from a returned item were already used. Points you earn next cover it first."}</p>}
    {wallet.next_expiry && <p>{vi ? `${rewardNumber(wallet.next_expiry.points, locale)} điểm hết hạn ngày ${day(wallet.next_expiry.expires_at, locale)}` : `${rewardNumber(wallet.next_expiry.points, locale)} points expire on ${day(wallet.next_expiry.expires_at, locale)}`}</p>}
    {wallet.terms ? <RewardRules terms={wallet.terms} locale={locale} /> : <p>{vi ? "Cửa hàng đang tạm dừng tích và dùng điểm." : "Earning and using points is paused."}</p>}
    {wallet.terms && <PersonalOffer offers={offers} locale={locale} />}
    {wallet.entries.length > 0 && <><h3>{vi ? "Lịch sử điểm" : "Points history"}</h3><ul className="account-orders">
      {wallet.entries.map((row, index) => <li key={index}>
        {((row.offer && offerKinds[row.kind]) || kinds[row.kind])[vi ? 0 : 1]}: <strong>{row.points > 0 ? "+" : "−"}{rewardNumber(Math.abs(row.points), locale)}</strong>
        <span>{day(row.created_at, locale)}{row.order_id && <> · <Link to={`/orders/${row.order_id}`}>{vi ? "Xem đơn hàng" : "View order"}</Link></>}</span>
      </li>)}
    </ul></>}
  </>;
}
