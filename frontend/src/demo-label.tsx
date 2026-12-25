import type { Locale } from "./api";

/** Stands by every number that rests on simulated orders or people. */
export function DemoLabel({ locale }: { locale: Locale }) {
  return <span className="demo-label">{locale === "vi" ? "Dữ liệu demo" : "Demo data"}</span>;
}
