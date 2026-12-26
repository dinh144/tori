import { useSearchParams } from "react-router";
import type { Locale } from "./api";
import { LaunchBuilds } from "./launch-builds";
import type { Section } from "./launch-empty";
import { LaunchVotes } from "./launch-votes";
import { ViewTabs } from "./view-tabs";

const copy = {
  vi: {
    title: "Bình chọn cùng Tori.", intro: "Bầu cho sản phẩm bạn muốn Tori nhập về và xem xe khách khác tự ráp.",
    choose: "Chọn mục", products: "Sản phẩm sắp về", builds: "Xe của khách",
  },
  en: {
    title: "Vote with Tori.", intro: "Vote for what Tori should stock next and see bikes other customers built.",
    choose: "Choose a section", products: "Upcoming products", builds: "Customer builds",
  },
};

export function Launch({ locale }: { locale: Locale }) {
  const [params, setParams] = useSearchParams();
  const section: Section = params.get("section") === "builds" ? "builds" : "products";
  const text = copy[locale];
  return <>
    <h1>{text.title}</h1>
    <p>{text.intro}</p>
    <ViewTabs label={text.choose} value={section} views={(["products", "builds"] as const).map((key) => [key, text[key]] as const)} choose={(key) => setParams({ section: key })}>
      {section === "products" ? <LaunchVotes locale={locale} /> : <LaunchBuilds locale={locale} />}
    </ViewTabs>
  </>;
}
