import { useSearchParams } from "react-router";
import type { Locale } from "./api";
import { Button } from "./components/ui/button";
import { Poster } from "./media";
import { ViewTabs } from "./view-tabs";

type Section = "products" | "builds";
type Item = { image: string; name: Record<Locale, string>; intro: Record<Locale, string> };

const copy = {
  vi: {
    title: "Bình chọn cùng Tori.", intro: "Chọn sản phẩm bạn muốn Tori nhập về và xem xe khách khác tự ráp. Bình chọn sắp mở.",
    choose: "Chọn mục", products: "Sản phẩm sắp về", builds: "Xe của khách", sample: "Mẫu", soon: "Sắp mở",
    empty: {
      products: "Chưa có sản phẩm nào để bình chọn. Sản phẩm sẽ hiện ở đây khi Tori chọn được hàng muốn nhập.",
      builds: "Chưa có xe nào của khách. Xe sẽ hiện ở đây sau khi khách gửi và Tori duyệt.",
    },
  },
  en: {
    title: "Vote with Tori.", intro: "Choose what Tori should stock next and see bikes other customers built. Voting opens soon.",
    choose: "Choose a section", products: "Upcoming products", builds: "Customer builds", sample: "Sample", soon: "Opening soon",
    empty: {
      products: "No products to vote on yet. They will appear here once Tori picks what it might stock.",
      builds: "No customer builds yet. Bikes will appear here after a customer shares one and Tori approves it.",
    },
  },
};

const samples: Record<Section, Item[]> = {
  products: [
    { image: "/bench/helmet.webp", name: { vi: "Mũ bảo hiểm có lưỡi trai", en: "Helmet with a visor" },
      intro: { vi: "Che nắng khi đạp xe ban ngày.", en: "Shades your eyes on daytime rides." } },
    { image: "/bench/jersey.webp", name: { vi: "Áo đạp xe khóa kéo", en: "Zip-up jersey" },
      intro: { vi: "Kéo khóa xuống cho mát khi leo dốc.", en: "Unzip it to cool down on climbs." } },
    { image: "/bench/tools.webp", name: { vi: "Bộ lục giác bốn cỡ", en: "Four-piece hex key set" },
      intro: { vi: "Tự chỉnh yên và ghi đông tại nhà.", en: "Adjust your saddle and handlebar at home." } },
  ],
  builds: [
    { image: "/pilot/city-poster.webp", name: { vi: "Xe đi chợ cuối tuần", en: "Weekend market bike" },
      intro: { vi: "Thêm giỏ mây phía trước và baga phía sau để chở đồ.", en: "A wicker basket and a rear rack carry the shopping." } },
    { image: "/pilot/gravel-poster.webp", name: { vi: "Xe đi đường sỏi", en: "Gravel road bike" },
      intro: { vi: "Ghi đông cong, lốp viền nâu cho những chuyến đi xa.", en: "Drop bars and tan-wall tires for long trips." } },
    { image: "/pilot/mtb-poster.webp", name: { vi: "Xe leo núi màu vàng", en: "Yellow trail bike" },
      intro: { vi: "Lốp to bám tốt trên đường đất.", en: "Wide tires that grip on dirt trails." } },
  ],
};

export function LaunchCards({ section, items, locale }: { section: Section; items: Item[]; locale: Locale }) {
  const text = copy[locale];
  if (!items.length) return <p className="catalogue">{text.empty[section]}</p>;
  return <ul className="catalogue cards" aria-label={text[section]}>
    {items.map(({ image, name, intro }) => <li className="card bike-card" key={image}>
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
      <LaunchCards section={section} items={samples[section]} locale={locale} />
    </ViewTabs>
  </>;
}
