import { dongBound } from "./rate-credit";

/** Convert just the moved handles to the catalogue's VND query parameters. */
export function priceRangeChanges(min: string, max: string, ceiling: number, before: readonly number[], after: readonly number[], rate?: string) {
  const [lower, upper] = after;
  const changes: Record<string, string> = {};
  const inDong = (value: number, side: "from" | "to") => rate ? dongBound(value, rate, side) : value;
  // Two handles can display the same whole dollar even when their exact dong bounds differ.
  if (lower !== before[0]) {
    changes.min_price_vnd = lower === 0 ? "" : String(Math.min(inDong(lower, "from"), max ? Number(max) : Infinity));
  }
  if (upper !== before[1]) {
    changes.max_price_vnd = upper === ceiling ? "" : String(Math.max(inDong(upper, "to"), Number(min)));
  }
  return changes;
}
