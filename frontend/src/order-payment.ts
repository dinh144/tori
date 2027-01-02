import { ShopApiError, shopRequest } from "./api";
import type { Order } from "./customer-order";

export const testMode = { vi: "Chế độ thử: không trừ tiền thật.", en: "Test mode: no real money is charged." };

export type PaymentOrder = Pick<Order, "bank" | "cash" | "cancelled" | "state" | "payment_status" | "lines" | "workshop" | "currency" | "total_minor" | "deposit_minor">;

export function paymentState(order?: PaymentOrder | null, knownState?: string) {
  const state = order?.state ?? knownState;
  if (order?.payment_status === "checking" || state === "checking") return "checking";
  if (state === "closed" || order?.cancelled) return "closed";
  if (state === "kept") return "kept";
  if (state === "pending" && order?.payment_status === "unpaid") {
    return order.total_minor > 0 && !order.bank && !order.cash ? "card" : "pending";
  }
  return "uncertain";
}

/** Follow an unresolved order at the delivery page's cadence, pausing in the background. */
export function watchPaymentOrder<T extends PaymentOrder>(path: string, onRead: (order: T) => void, onError: (error: unknown, read: boolean) => void, recovering = false) {
  let timer = 0;
  let active: AbortController | undefined;
  let read = false;
  let delay = 15_000;
  let settled = false;
  const update = async () => {
    if (settled || active || document.hidden) return;
    const request = new AbortController();
    active = request;
    const timeout = window.setTimeout(() => request.abort(), 15_000);
    try {
      const order = await shopRequest<T>(path, "GET", undefined, undefined, request.signal);
      if (active !== request) return;
      read = true;
      const state = paymentState(order);
      // Preserve the existing transfer refresh while the bank is awaiting payment.
      delay = state === "pending" && order.bank ? 5000 : 15_000;
      settled = state === "kept" || state === "closed";
      onRead(order);
    } catch (error) {
      if (active !== request) return;
      settled = !read && !recovering && error instanceof ShopApiError && [401, 403, 404].includes(error.status);
      onError(error, read);
    } finally {
      window.clearTimeout(timeout);
      if (active === request) {
        active = undefined;
        if (!settled && !document.hidden) timer = window.setTimeout(update, delay);
      }
    }
  };
  const pause = () => {
    window.clearTimeout(timer);
    active?.abort();
    active = undefined;
  };
  const visibility = () => {
    if (document.hidden) pause();
    else void update();
  };
  void update();
  document.addEventListener("visibilitychange", visibility);
  return () => { pause(); document.removeEventListener("visibilitychange", visibility); };
}
