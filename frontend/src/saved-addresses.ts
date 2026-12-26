import type { Locale } from "./api";
import type { Province } from "./place-picker";
import places from "./provinces.json";

export interface SavedAddress {
  id: string;
  label: string | null;
  recipient_name: string;
  phone: string;
  locality: string;
  ward: string | null;
  street: string;
  is_default: boolean;
  created_at: string;
  updated_at: string;
}

export interface ServedZone {
  locality: string;
  name_vi: string | null;
  name_en: string | null;
}

export function mergeServedProvinces(zones: ServedZone[]): Province[] {
  const served = new Map(zones.map((zone) => [zone.locality, zone]));
  const known = new Set(places.map((place) => place.code));
  return [
    ...places.filter((place) => served.has(place.code)),
    ...Array.from(served.values()).flatMap(({ locality, name_vi, name_en }) =>
      !known.has(locality) && name_vi && name_en
        ? [{ code: locality, name_vi, name_en, wards: [] }]
        : []),
  ];
}

export function formatSavedAddress(
  entry: Pick<SavedAddress, "locality" | "ward" | "street">,
  provinces: Province[],
  locale: Locale,
): string {
  // A saved address outlives the shop's delivery area, so its name also comes from the full list.
  const province = [...provinces, ...places].find((item) => item.code === entry.locality);
  const provinceName = province?.[locale === "vi" ? "name_vi" : "name_en"] ?? entry.locality;
  return [entry.street, entry.ward, provinceName].filter(Boolean).join(", ");
}
