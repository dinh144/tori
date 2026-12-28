import { Heart } from "lucide-react";
import { useEffect, useState } from "react";
import { useLocation, useNavigate } from "react-router";
import type { Locale } from "./api";
import { Button } from "./components/ui/button";
import type { Saved } from "./favourites";
import { extraPart } from "./lazy-page";
import { request } from "./staff-request";
import "./favourites.css";

const HeartButton = extraPart(async () => (await import("./favourites")).HeartButton);

export function ProductHeart(props: { slug: string; name: string; locale: Locale }) {
  const { key, pathname, search } = useLocation();
  const navigate = useNavigate();
  const [saved, setSaved] = useState<{ key: string; data: Saved }>();
  useEffect(() => {
    const controller = new AbortController();
    void request<Saved>("/me/favourites/slugs", { signal: controller.signal }).then((data) => {
      if (!controller.signal.aborted) setSaved({ key, data });
    }, () => {});
    return () => controller.abort();
  }, [key]);
  const data = saved?.key === key ? saved.data : undefined;
  if (data === undefined || data?.customer === false) return null;
  if (data) return <HeartButton {...props} initial={data} />;

  const { locale, name } = props;
  return <span className="heart"><Button variant="outline" size="icon" aria-pressed={false}
    aria-label={locale === "vi" ? `Yêu thích: ${name}` : `Favourite: ${name}`}
    onClick={() => void navigate("/account/login", { state: { next: pathname + search } })}
  ><Heart aria-hidden="true" /></Button></span>;
}
