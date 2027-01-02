import { Link } from "react-router";
import type { Locale } from "./api";
import { Button } from "./components/ui/button";
import { Nothing } from "./states";

export type Section = "products" | "builds";

export function EmptySection({ section, locale }: { section: Section; locale: Locale }) {
  const vi = locale === "vi";
  const products = section === "products";
  return <div className="launch-empty"><Nothing next={<Button render={<Link to={products ? "/launch?section=builds" : "/bench"} />}>
    {products ? vi ? "Xem xe của khách" : "View customer builds" : vi ? "Ráp thử" : "Try the bench"}
  </Button>}>
    {products ? vi ? "Chưa có sản phẩm để bình chọn" : "No products to vote on yet" : vi ? "Chưa có xe được duyệt" : "No approved builds yet"}
  </Nothing></div>;
}
