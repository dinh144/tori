import { findBrandLogo } from "./brand-logos";

// The product's name usually carries the brand; then the mark says nothing more to a screen reader.
export function BrandLogo({ brand, name }: { brand?: string | null; name: string }) {
  const label = brand?.trim();
  if (!label) return <span className="brand-mark" />;
  const said = name.toLowerCase().includes(label.toLowerCase());
  const logo = findBrandLogo(label);
  return <span className="brand-mark">{logo
    ? <img src={`/brands/${logo[0]}`} width={Math.round(logo[1] * .75)} height={Math.round(logo[2] * .75)} alt={said ? "" : label} loading="lazy" />
    : <span aria-hidden={said || undefined}>{label}</span>}</span>;
}
