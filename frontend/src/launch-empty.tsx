import type { Locale } from "./api";

export type Section = "products" | "builds";

const copy: Record<Locale, Record<Section, string>> = {
  vi: {
    products: "Chưa có sản phẩm nào để bình chọn. Sản phẩm sẽ hiện ở đây khi Tori chọn được hàng muốn nhập.",
    builds: "Chưa có xe nào của khách. Xe sẽ hiện ở đây sau khi khách gửi và Tori duyệt.",
  },
  en: {
    products: "No products to vote on yet. They will appear here once Tori picks what it might stock.",
    builds: "No customer builds yet. Bikes will appear here after a customer shares one and Tori approves it.",
  },
};

export const EmptySection = ({ section, locale }: { section: Section; locale: Locale }) => <p className="catalogue">{copy[locale][section]}</p>;
