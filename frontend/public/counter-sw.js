// The worker of the desk pages (/admin…, see src/desk-app.tsx). It stores nothing: a page always comes from the
// server, and only when the server cannot be reached does this file answer with a page that says so.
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
  h1 { margin: 0; font-size: 1.75rem; line-height: 1.25; }
  button { min-height: 2.75rem; padding: .5rem 1.25rem; border: 0; border-radius: 99rem; background: var(--inverse); color: var(--on-inverse); font: inherit; font-weight: 700; cursor: pointer; }
  button:focus-visible { outline: 3px solid var(--text); outline-offset: 3px; }
</style>
<main><h1></h1><p></p><button type="button"></button></main>
<script>
  let locale, theme;
  try {
    locale = localStorage.getItem("tori-locale");
    theme = localStorage.getItem("tori-admin-theme");
  } catch { /* closed storage: Vietnamese and the device's theme */ }
  const [title, text, again] = locale === "en"
    ? ["No connection to the shop", "Sales need a connection. Do not take the customer's cash now. A cart you had started is kept on this device. This page opens again when the connection is back.", "Try again"]
    : ["Mất kết nối với cửa hàng", "Phải có kết nối mới bán được. Lúc này đừng nhận tiền của khách. Giỏ hàng đang làm dở vẫn được giữ trên máy này. Trang tự mở lại khi có kết nối.", "Thử lại"];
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

addEventListener("install", (event) => event.waitUntil(skipWaiting()));
addEventListener("activate", (event) => event.waitUntil(clients.claim()));

addEventListener("fetch", (event) => {
  if (event.request.mode !== "navigate" || !/^\/admin(?:\/|$)/i.test(new URL(event.request.url).pathname)) return;
  event.respondWith(fetch(event.request).catch(() => new Response(offline, { status: 503, headers: { "Content-Type": "text/html; charset=utf-8" } })));
});
