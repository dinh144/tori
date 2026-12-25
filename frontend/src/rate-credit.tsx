import { priceText, type Display, type Locale, type UsdRate } from "./api";
import { day } from "./warranty";

/** The exact rate as a fraction; a JavaScript number would round some prices to another cent. */
function fraction(rate: string) {
  const [whole, part = ""] = rate.split(".");
  return [BigInt(whole + part), 10n ** BigInt(part.length)] as const;
}

/** US cents for a price in dong, rounded as the server does (charge_minor in rates.py): half up, at least one cent. */
export function usdCents(vnd: number, rate: string) {
  const [dong, dollar] = fraction(rate);
  const cents = Number((BigInt(vnd) * 200n * dollar + dong) / (2n * dong));
  return vnd > 0 ? Math.max(1, cents) : cents;
}

/** A workshop price: free, or in the buyer's currency as the checkout charges it. */
export function servicePrice({ assessment, price_vnd }: { assessment: boolean; price_vnd: number }, rate: UsdRate | null | undefined, display: Display) {
  if (assessment) return display.locale === "vi" ? "Miễn phí" : "Free";
  return priceText(price_vnd, rate?.vnd_per_usd ? usdCents(price_vnd, rate.vnd_per_usd) : null, false, display);
}

/** A typed dollar bound in dong: the lowest or the highest price that shows exactly this amount. */
export function dongBound(dollars: number, rate: string, side: "from" | "to") {
  const [dong, dollar] = fraction(rate);
  const below = (halfCents: number) => Number((BigInt(halfCents) * dong - 1n) / (200n * dollar));
  return side === "from" ? Math.max(0, below(dollars * 200 - 1) + 1) : below(dollars * 200 + 1);
}

export function RateCredit({ locale, rate }: { locale: Locale; rate?: UsdRate | null }) {
  if (!rate) return null;
  return <small>
    {locale === "vi" ? "Giá USD chỉ mang tính tham khảo. Xem tổng tiền khi thanh toán." : "USD prices are estimates. Check the total at checkout."}{" "}
    {rate.source === "ExchangeRate-API" ? <a href="https://www.exchangerate-api.com">Rates By Exchange Rate API</a> : rate.source}
    {" · "}<time dateTime={rate.effective_on}>{day(rate.effective_on, locale)}</time>
  </small>;
}
