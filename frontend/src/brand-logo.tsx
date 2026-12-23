import { brandLogos } from "./brand-logos";

// The product's name usually carries the brand; then the mark says nothing more to a screen reader.
export function BrandLogo({ brand, name }: { brand?: string | null; name: string }) {
  if (!brand) return <span className="brand-mark" />;
  const said = name.toLowerCase().includes(brand.toLowerCase());
  const logo = brandLogos[brand];
  return <span className="brand-mark">{logo
    ? <img src={`/brands/${logo[0]}`} width={Math.round(logo[1] * .75)} height={Math.round(logo[2] * .75)} alt={said ? "" : brand} loading="lazy" />
    : <span aria-hidden={said || undefined}>{brand}</span>}</span>;
}
