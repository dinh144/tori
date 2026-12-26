import { getBench } from "./api";
import type { Locale } from "./api";
import { reasonText } from "./bench-data";
import type { BenchItem } from "./bench-data";

export type CartBike = { slug: string; name: string };
/** The bike to open the bench with, and why the part does not fit. */
export type Misfit = { bike: string; text: string };

/** The parts that fit none of these bikes, by the verdicts of the Ride Bench. "Unknown" is no verdict against a part. */
export function misfits(benches: (CartBike & { items: BenchItem[] })[], locale: Locale) {
  const found = new Map<string, Misfit>();
  for (const { slug } of benches[0]?.items ?? []) {
    const fits = benches.map(({ items }) => items.find((item) => item.slug === slug)?.fit);
    if (!fits.every((fit) => fit?.result === "does_not_fit")) continue;
    const text = benches.map(({ name }, index) => {
      const reason = reasonText(fits[index]!.reason, locale);
      return `${locale === "vi" ? "Không vừa với" : "Does not fit"} ${name}: ${reason[0].toLowerCase()}${reason.slice(1)}`;
    }).join(" ");
    found.set(slug, { bike: benches[0].slug, text });
  }
  return found;
}

export const findMisfits = async (bikes: CartBike[], locale: Locale, signal: AbortSignal) =>
  misfits(await Promise.all(bikes.map(async (bike) => ({ ...bike, items: await getBench(bike.slug, locale, signal) }))), locale);
