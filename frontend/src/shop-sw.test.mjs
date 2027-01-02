import { readFileSync } from "node:fs";
import { runInNewContext } from "node:vm";
import { expect, it, vi } from "vitest";

const script = readFileSync(new URL("../public/shop-sw.js", import.meta.url), "utf8");

function receive(response, noticeId = "shipment") {
  const handlers = new Map();
  const fetch = vi.fn().mockResolvedValue(response);
  const showNotification = vi.fn();
  runInNewContext(script, {
    addEventListener: (type, handler) => handlers.set(type, handler),
    fetch,
    self: { registration: { showNotification } },
  });
  const waitUntil = vi.fn();
  handlers.get("push")({
    data: { json: () => ({ subscription_id: "device", notice_id: noticeId }) },
    waitUntil,
  });
  return { fetch, showNotification, done: waitUntil.mock.calls[0][0] };
}

it.each([401, 404])("does not show order details when the server refuses access (%s)", async (status) => {
  const { fetch, showNotification, done } = receive({ ok: false, status });
  await done;
  expect(fetch).toHaveBeenCalledWith("/api/me/push/message", expect.objectContaining({ credentials: "same-origin", cache: "no-store" }));
  expect(showNotification).not.toHaveBeenCalled();
});

it.each([["en", "Order shipped"], ["vi", "Đơn hàng đã gửi"]])("shows the verified alert in %s and links to its order", async (locale, title) => {
  const { showNotification, done } = receive({ ok: true, json: () => ({ kind: "order_shipped", locale, order_code: "ABC", order_id: "own-order" }) });
  await done;
  expect(showNotification).toHaveBeenCalledWith(`${title} #ABC`, expect.objectContaining({ data: { url: "/orders/own-order" } }));
});

it("keeps separate parcel alerts and reuses the tag when the same alert is retried", async () => {
  const response = { ok: true, json: () => ({ kind: "order_shipped", locale: "en", order_code: "ABC", order_id: "own-order" }) };
  const alerts = ["shipment", "other-shipment", "shipment"].map((id) => receive(response, id));
  await Promise.all(alerts.map(({ done }) => done));
  const [first, second, retry] = alerts.map(({ showNotification }) => showNotification.mock.calls[0][1].tag);
  expect(first).toBeTruthy();
  expect(second).toBeTruthy();
  expect(second).not.toBe(first);
  expect(retry).toBe(first);
});

it.each([true, false])("refreshes an open order before focusing it (%s)", async (navigates) => {
  const handlers = new Map();
  const path = "/orders/own-order";
  const focus = vi.fn();
  const client = {
    url: `https://tori.test${path}`,
    navigate: vi.fn(async () => navigates ? { focus } : null),
    focus: vi.fn(),
  };
  const close = vi.fn();
  const clients = { matchAll: vi.fn().mockResolvedValue([client]), openWindow: vi.fn() };
  runInNewContext(script, { addEventListener: (type, handler) => handlers.set(type, handler), clients, URL });
  const waitUntil = vi.fn();
  handlers.get("notificationclick")({ notification: { close, data: { url: path } }, waitUntil });
  await waitUntil.mock.calls[0][0];
  expect(close).toHaveBeenCalledOnce();
  expect(client.navigate).toHaveBeenCalledWith(path);
  expect(client.focus).not.toHaveBeenCalled();
  if (navigates) {
    expect(focus).toHaveBeenCalledOnce();
    expect(clients.openWindow).not.toHaveBeenCalled();
  } else {
    expect(focus).not.toHaveBeenCalled();
    expect(clients.openWindow).toHaveBeenCalledWith(path);
  }
});
