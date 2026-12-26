import type { Locale } from "./api";

/** On its own, so an order page does not load the wallet. */
export const rewardNumber = (value: number, locale: Locale) => new Intl.NumberFormat(locale === "vi" ? "vi-VN" : "en-US").format(value);
