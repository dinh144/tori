import type { Locale } from "./api";

export function RecallWarning({ slug, locale }: { slug?: string; locale: Locale }) {
  if (slug !== "trek-marlin-6-gen-3") return null;
  return <strong className="block">
    {locale === "vi" ? "Thu hồi một số xe Trek Marlin · Kiểm tra số sê-ri WTU với Trek trước khi đi xe" : "Recall for certain Trek Marlin bikes · Check the WTU serial number with Trek before riding"}
  </strong>;
}
