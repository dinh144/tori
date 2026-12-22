import { useEffect, useState } from "react";
import { shopRequest } from "./api";
import type { Locale } from "./api";

export type Store = { id: number; code: string; name_vi: string; name_en: string };

export const storeName = (store: Store, locale: Locale) => locale === "vi" ? store.name_vi.replace(/^Thành phố /, "TP. ") : store.name_en;

/** The shop's stores; undefined until they are known. */
export function useStores() {
  const [stores, setStores] = useState<Store[]>();
  useEffect(() => {
    let active = true;
    void shopRequest<Store[]>("/stores").then((rows) => { if (active) setStores(rows); }, () => {});
    return () => { active = false; };
  }, []);
  return stores;
}
