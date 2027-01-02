import { useEffect, useState } from "react";
import { Link } from "react-router";
import { ShopApiError, shopRequest, type Locale } from "./api";
import { Loading, Nothing } from "./states";

type Job = {
  id: string;
  completed_on: string;
  store: Record<Locale, string>;
  service: Record<Locale, string>;
  work: string[];
  parts: { name: string; quantity: number }[];
  note: string | null;
};
type History = { bike_id: string | null; bike_name: string | null; jobs: Job[] };

export const historyTitle = { en: "Service history", vi: "Lịch sử dịch vụ" };

const copy = {
  en: {
    back: "Back to account",
    empty: "You have no completed workshop jobs yet.",
    unlinked: "Jobs without a linked bike",
    signIn: "Sign in to see your service history",
    error: "Could not load your service history.",
    parts: "Parts used",
  },
  vi: {
    back: "Quay lại tài khoản",
    empty: "Bạn chưa có dịch vụ sửa chữa hoặc bảo dưỡng nào đã hoàn tất.",
    unlinked: "Dịch vụ chưa gắn với xe",
    signIn: "Đăng nhập để xem lịch sử dịch vụ",
    error: "Không thể tải lịch sử dịch vụ của bạn.",
    parts: "Phụ tùng đã dùng",
  },
};

export function AccountServiceHistory({ locale }: { locale: Locale }) {
  const words = copy[locale];
  const [history, setHistory] = useState<History[]>();
  const [failure, setFailure] = useState<"signIn" | "error">();
  useEffect(() => {
    let active = true;
    void shopRequest<History[]>("/me/service-history").then((groups) => {
      if (active) setHistory(groups);
    }).catch((error: unknown) => {
      if (active) setFailure(error instanceof ShopApiError && error.status === 401 ? "signIn" : "error");
    });
    return () => { active = false; };
  }, []);
  const date = new Intl.DateTimeFormat(locale === "vi" ? "vi-VN" : "en", {
    dateStyle: "long", timeZone: "UTC",
  });

  return <section className="account-panel" aria-labelledby="service-history-title">
    <h1 id="service-history-title">{historyTitle[locale]}</h1>
    <Link to="/account">{words.back}</Link>
    {failure === "signIn" && <Link to="/account/login">{words.signIn}</Link>}
    {failure === "error" && <p role="alert">{words.error}</p>}
    {!history && !failure && <Loading locale={locale} />}
    {history?.length === 0 && <Nothing>{words.empty}</Nothing>}
    {history?.map((group) => <section key={group.bike_id ?? "unlinked"}>
      <h2>{group.bike_name ?? words.unlinked}</h2>
      <ul className="account-addresses w-full">
        {group.jobs.map((job) => <li key={job.id} className="address-card">
          <h3 className="m-0">{job.service[locale]}</h3>
          <p><time dateTime={job.completed_on}>{date.format(new Date(job.completed_on))}</time> · {job.store[locale]}</p>
          {job.work.length > 0 && <ul className="list-disc ps-5">
            {job.work.map((work, index) => <li key={index}>{work}</li>)}
          </ul>}
          {job.parts.length > 0 && <><p><strong>{words.parts}</strong></p><ul className="list-disc ps-5">
            {job.parts.map((part) => <li key={part.name}>{part.name} × {part.quantity}</li>)}
          </ul></>}
          {job.note && <p className="whitespace-pre-wrap">{job.note}</p>}
        </li>)}
      </ul>
    </section>)}
  </section>;
}
