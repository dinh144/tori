import { useSearchParams } from "react-router";
import type { Locale } from "./api";
import { Button } from "./components/ui/button";
import { Poster } from "./media";
import type { Section } from "./launch-empty";
import { LaunchVotes } from "./launch-votes";
import { ViewTabs } from "./view-tabs";

type Item = { image: string; name: Record<Locale, string>; intro: Record<Locale, string> };

const copy = {
  vi: {
    title: "Bình chọn cùng Tori.", intro: "Bầu cho sản phẩm bạn muốn Tori nhập về và xem xe khách khác tự ráp.",
    choose: "Chọn mục", products: "Sản phẩm sắp về", builds: "Xe của khách", sample: "Mẫu", soon: "Sắp mở",
  },
  en: {
    title: "Vote with Tori.", intro: "Vote for what Tori should stock next and see bikes other customers built.",
    choose: "Choose a section", products: "Upcoming products", builds: "Customer builds", sample: "Sample", soon: "Opening soon",
  },
};

const sampleBuilds: Item[] = [
  { image: "/pilot/city-poster.webp", name: { vi: "Xe đi chợ cuối tuần", en: "Weekend market bike" },
    intro: { vi: "Thêm giỏ mây phía trước và baga phía sau để chở đồ.", en: "A wicker basket and a rear rack carry the shopping." } },
  { image: "/pilot/gravel-poster.webp", name: { vi: "Xe đi đường sỏi", en: "Gravel road bike" },
    intro: { vi: "Ghi đông cong, lốp viền nâu cho những chuyến đi xa.", en: "Drop bars and tan-wall tires for long trips." } },
  { image: "/pilot/mtb-poster.webp", name: { vi: "Xe leo núi màu vàng", en: "Yellow trail bike" },
    intro: { vi: "Lốp to bám tốt trên đường đất.", en: "Wide tires that grip on dirt trails." } },
];

// Replaced by real ones when customers can send their bikes.
function SampleBuilds({ locale }: { locale: Locale }) {
  const text = copy[locale];
  return <ul className="catalogue cards" aria-label={text.builds}>
    {sampleBuilds.map(({ image, name, intro }) => <li className="card bike-card" key={image}>
      <Poster path={image} name="" locale={locale} />
      <span className="eyebrow">{text.sample}</span>
      <h2>{name[locale]}</h2>
      <p>{intro[locale]}</p>
      <div className="card-actions">
        <Button variant="outline" disabled aria-label={`${text.soon}: ${name[locale]}`}>{text.soon}</Button>
      </div>
    </li>)}
  </ul>;
}

export function Launch({ locale }: { locale: Locale }) {
  const [params, setParams] = useSearchParams();
  const section: Section = params.get("section") === "builds" ? "builds" : "products";
  const text = copy[locale];
  return <>
    <h1>{text.title}</h1>
    <p>{text.intro}</p>
    <ViewTabs label={text.choose} value={section} views={(["products", "builds"] as const).map((key) => [key, text[key]] as const)} choose={(key) => setParams({ section: key })}>
      {section === "products" ? <LaunchVotes locale={locale} /> : <SampleBuilds locale={locale} />}
    </ViewTabs>
  </>;
}
