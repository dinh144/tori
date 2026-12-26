import { useEffect, useState } from "react";
import { shopRequest } from "./api";

type Offer = {
  id: number; points: number; reason: "bike" | "service" | "order"; since: string; ends_at: string;
  service_vi: string | null; service_en: string | null; min_vnd: number | null;
};
export type Offers = { enabled: boolean; available: boolean; offer: Offer | null; free_visit_order?: string | null };

export type OffersState = ReturnType<typeof useOffers>;

/** The offer and its switch stand apart on the account page, so the page holds what both show. */
export function useOffers(customer: boolean) {
  const [offers, setOffers] = useState<Offers>();
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    if (!customer) return;
    let active = true;
    void shopRequest<Offers>("/me/offers").then((loaded) => { if (active) setOffers(loaded); }, () => { if (active) setFailed(true); });
    return () => { active = false; };
  }, [customer]);

  async function choose(enabled: boolean) {
    setBusy(true);
    setFailed(false);
    try {
      setOffers(await shopRequest<Offers>("/me/offers", "PUT", { enabled }));
    } catch {
      setFailed(true);
    } finally {
      setBusy(false);
    }
  }
  return { offers, busy, failed, choose };
}
