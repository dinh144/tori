// The worker of the shop's pages (see src/install-app.tsx). Like counter-sw.js it stores nothing: prices, stock,
// carts and orders always come from the server, and a release has no old copy to replace. Only a page that
// cannot be loaded at all is answered here.
const offline = `<!doctype html>
<html lang="vi">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Tori</title>
<style>
  :root { color-scheme: light; --surface: #f6f8f9; --text: #20282d; --panel: #fff; --inverse: #50591b; --on-inverse: #fff; }
  [data-theme="dark"] { color-scheme: dark; --surface: #171c20; --text: #f5f8f9; --panel: #222a30; --inverse: #d5e67d; --on-inverse: #252c0b; }
  body { display: grid; place-items: center; min-height: 100vh; box-sizing: border-box; margin: 0; padding: 1rem; background: var(--surface); color: var(--text); font: 1rem/1.5 "Be Vietnam Pro", system-ui, sans-serif; }
  main { max-width: 32rem; padding: 1.5rem; border-radius: 1rem; background: var(--panel); }
  strong { font-size: 1.75rem; letter-spacing: -.07em; }
  h1 { margin: .5rem 0 0; font-size: 1.75rem; line-height: 1.25; }
  button { min-height: 2.75rem; padding: .5rem 1.25rem; border: 0; border-radius: 99rem; background: var(--inverse); color: var(--on-inverse); font: inherit; font-weight: 700; cursor: pointer; }
  button:focus-visible { outline: 3px solid var(--text); outline-offset: 3px; }
</style>
<main><strong>Tori</strong><h1></h1><p></p><button type="button"></button></main>
<script>
  let locale, theme;
  try {
    locale = localStorage.getItem("tori-locale");
    theme = localStorage.getItem("tori-theme");
  } catch { /* closed storage: Vietnamese and the device's theme */ }
  const [title, text, again] = locale === "en"
    ? ["Cannot reach Tori", "This page could not load. Check your network, then try again. It opens by itself when the connection is back.", "Try again"]
    : ["Không kết nối được với Tori", "Chưa tải được trang này. Bạn kiểm tra mạng rồi thử lại nhé. Trang tự mở khi có kết nối.", "Thử lại"];
  const root = document.documentElement;
  root.lang = locale === "en" ? "en" : "vi";
  root.dataset.theme = theme === "dark" || theme !== "light" && matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  document.title = title + " | Tori";
  document.querySelector("h1").textContent = title;
  document.querySelector("p").textContent = text;
  const button = document.querySelector("button");
  button.textContent = again;
  button.onclick = () => location.reload();
  // The "online" event comes before the shop can be reached, and never when only the shop was down.
  setInterval(() => fetch("/api/health").then((answer) => { if (answer.ok) location.reload(); }, () => {}), 2000);
</script>`;

// A new release takes over at once; with nothing stored there is nothing an open page could lose.
addEventListener("install", () => skipWaiting());

addEventListener("push", (event) => {
  event.waitUntil((async () => {
    const message = event.data?.json();
    if (!message?.subscription_id || !message?.notice_id) return;
    const response = await fetch("/api/me/push/message", {
      method: "POST",
      credentials: "same-origin",
      cache: "no-store",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(message),
    });
    if (!response.ok) return;
    const { kind, locale, order_code, order_id } = await response.json();
    const vi = locale === "vi";
    const titles = {
      order_confirmed: vi ? "Đơn hàng đã xác nhận" : "Order confirmed",
      order_shipped: vi ? "Đơn hàng đã gửi" : "Order shipped",
      order_delivered: vi ? "Đơn hàng đã giao" : "Order delivered",
      order_ready: vi ? "Đơn hàng sẵn sàng nhận" : "Order ready for pickup",
    };
    if (!Object.hasOwn(titles, kind) || !order_id) return;
    await self.registration.showNotification(`${titles[kind]} #${order_code}`, {
      icon: "/icon-192.png",
      badge: "/icon-192.png",
      tag: `order-${message.notice_id}`,
      data: { url: `/orders/${order_id}` },
    });
  })().catch(() => {}));
});

addEventListener("notificationclick", (event) => {
  event.notification.close();
  const url = event.notification.data?.url ?? "/account";
  event.waitUntil(clients.matchAll({ type: "window" }).then(async (all) => {
    for (const client of all) {
      if (new URL(client.url).pathname !== url) continue;
      const refreshed = await client.navigate(url).catch(() => null);
      if (refreshed) return refreshed.focus();
    }
    return clients.openWindow(url);
  }));
});

addEventListener("fetch", (event) => {
  // The desk pages have their own worker and their own words.
  if (event.request.mode !== "navigate" || /^\/admin(\/|$)/i.test(new URL(event.request.url).pathname)) return;
  event.respondWith(fetch(event.request).catch(() => new Response(offline, { status: 503, headers: { "Content-Type": "text/html; charset=utf-8" } })));
});
