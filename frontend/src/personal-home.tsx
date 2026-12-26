import { useEffect, useState } from "react";
import { shopRequest } from "./api";
import type { Display, Locale } from "./api";
import { extraPart } from "./lazy-page";
import type { Personal } from "./suggestions";

const PersonalBlock = extraPart(async () => (await import("./suggestions")).PersonalBlock);

/** From the customer's own orders and bikes; a visitor who is not signed in gets nothing here. */
export function PersonalHome({ locale, currency }: Display) {
  const [found, setFound] = useState<{ locale: Locale; data: Personal }>();
  useEffect(() => {
    let active = true;
    void shopRequest<Personal>(`/me/home?locale=${locale}`).then((data) => { if (active) setFound({ locale, data }); }, () => {});
    return () => { active = false; };
  }, [locale]);
  if (found?.locale !== locale || !found.data.gear.length && !found.data.services.length) return null;
  return <PersonalBlock {...found.data} locale={locale} currency={currency} />;
}
