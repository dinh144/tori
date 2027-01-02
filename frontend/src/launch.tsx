import { useSearchParams } from "react-router";
import type { Locale } from "./api";
import { LaunchBuilds } from "./launch-builds";
import type { Section } from "./launch-empty";
import { LaunchVotes } from "./launch-votes";
import { PageHeader } from "./states";
import { ViewTabs } from "./view-tabs";
import "./launch.css";

const copy = {
  vi: {
    title: "Bạn muốn Tori nhập gì?", choose: "Chọn mục", products: "Bình chọn", builds: "Xe của khách",
  },
  en: {
    title: "What should Tori stock?", choose: "Choose a section", products: "Vote", builds: "Customer builds",
  },
};

export function Launch({ locale }: { locale: Locale }) {
  const [params, setParams] = useSearchParams();
  const section: Section = params.get("section") === "builds" ? "builds" : "products";
  const text = copy[locale];
  return <section className="launch-page">
    <PageHeader title={text.title} />
    <ViewTabs label={text.choose} value={section} views={(["products", "builds"] as const).map((key) => [key, text[key]] as const)} choose={(key) => setParams({ section: key })}>
      {section === "products" ? <LaunchVotes locale={locale} /> : <LaunchBuilds locale={locale} />}
    </ViewTabs>
  </section>;
}
