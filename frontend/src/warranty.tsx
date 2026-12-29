import type { Locale } from "./api";
import { useAdminData } from "./staff-request";
import "./warranty.css";

export type Term = {
  part: Record<Locale, string>; term: number | "lifetime"; condition: Record<Locale, string>;
  source_url: string; read_on: string; source_kind?: "shop" | null; ends_on?: string | null;
};

export const day = (value: string, locale: Locale) => new Intl.DateTimeFormat(locale === "vi" ? "vi-VN" : "en-US", { dateStyle: "medium", timeZone: "Asia/Ho_Chi_Minh" }).format(new Date(value));

export function termText(term: Term["term"], locale: Locale) {
  const vi = locale === "vi";
  if (term === "lifetime") return vi ? "Trọn đời" : "Lifetime";
  if (term === 0) return vi ? "Không có bảo hành cửa hàng" : "No shop warranty";
  const [count, unit] = term % 12 ? [term, "month"] : [term / 12, "year"];
  return vi ? `${count} ${unit === "year" ? "năm" : "tháng"}` : `${count} ${unit}${count === 1 ? "" : "s"}`;
}

export function TermList({ terms, locale }: { terms: Term[]; locale: Locale }) {
  const vi = locale === "vi";
  if (!terms.length) return <p>{vi ? "Chưa ghi nhận bảo hành, hãy hỏi cửa hàng." : "No recorded warranty, ask the store."}</p>;
  const sources = [...new Map(terms.flatMap(({ source_url, read_on, source_kind }) =>
    source_kind !== "shop" ? [[source_url, read_on] as const] : [],
  ))];
  const shop = terms.find((term) => term.source_kind === "shop");
  return <div className="warranty-terms">
    <dl>{terms.map((term) => <div key={term.part.en}>
      <dt>{term.part[locale]}</dt>
      <dd><strong>{termText(term.term, locale)}</strong>{term.term !== 0 && <p>{term.condition[locale]}</p>}</dd>
    </div>)}</dl>
    {shop && <p><a href={shop.source_url}>{vi ? "Thông tin từ cửa hàng" : "Shop listing"}</a> ({vi ? "kiểm tra ngày" : "inspected on"} {day(shop.read_on, locale)}).</p>}
    {sources.length > 0 && <p>{vi ? "Cửa hàng tóm tắt từ trang của hãng: " : "Summarised by the shop from the maker's page: "}
      {sources.map(([url, read], index) => <span key={url}>{index > 0 && ", "}<a href={url} target="_blank" rel="noreferrer">{new URL(url).hostname.replace("www.", "")}</a> ({vi ? "đọc ngày" : "read on"} {day(read, locale)})</span>)}.</p>}
  </div>;
}

export function ProductWarranty({ slug, locale }: { slug: string; locale: Locale }) {
  const vi = locale === "vi";
  const { data, error } = useAdminData<Term[]>(`/products/${encodeURIComponent(slug)}/warranty`);
  return <section className="product-facts" aria-labelledby="warranty-heading">
    <h2 id="warranty-heading">{vi ? "Bảo hành." : "Warranty."}</h2>
    <div>{data ? <TermList terms={data} locale={locale} />
      : <p>{error ? vi ? "Không tải được thông tin bảo hành. Hãy hỏi cửa hàng." : "Could not load the warranty. Ask the store." : vi ? "Đang tải…" : "Loading…"}</p>}</div>
  </section>;
}
