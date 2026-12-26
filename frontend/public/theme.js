// Set the initial theme before the application and its styles render.
(() => {
  const admin = /^\/admin(?:\/|$)/i.test(location.pathname);
  const key = admin ? "tori-admin-theme" : "tori-theme";
  let saved;
  let english = false;
  try {
    saved = localStorage.getItem(key);
    english = localStorage.getItem("tori-locale") === "en";
  } catch {
    // The device setting still applies when browser storage is unavailable.
  }
  document.documentElement.dataset.theme = saved === "dark" || saved !== "light" &&
    matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";

  if (english) document.documentElement.lang = "en";

  // The first picture of the home page; src/film.tsx shows the same file.
  if (location.pathname === "/") {
    const poster = document.createElement("link");
    poster.rel = "preload";
    poster.as = "image";
    poster.fetchPriority = "high";
    poster.href = `/film/film-${matchMedia("(max-aspect-ratio: 1/1)").matches ? "phone" : "wide"}.webp`;
    document.head.append(poster);
  }

  const ask = (rel, href, as) => {
    const link = document.createElement("link");
    link.rel = rel;
    if (as) link.as = as;
    link.crossOrigin = "anonymous";
    link.href = href;
    document.head.append(link);
  };

  // These pages wait for this answer, so it is asked for while the application still loads.
  // The address must be the one that the page asks for (src/api.ts, src/customer-order.tsx, src/checkout.tsx, src/admin.tsx).
  const bike = /^\/bikes(\/[^/]+)?$/.exec(location.pathname);
  const order = /^(\/orders\/[^/]+)(?:\/result)?$/.exec(location.pathname);
  const checkout = location.pathname === "/checkout" && !location.search;
  const answer = bike && (bike[1] || !location.search) ? `/bikes${bike[1] ?? ""}?${bike[1] ? "" : "limit=100&"}locale=${english ? "en" : "vi"}`
    : order ? order[1] : checkout ? "/cart" : admin ? "/me" : "";
  // The page takes this answer itself (src/early.ts): Safari never reuses a preloaded address for fetch (WebKit bug 236009).
  if (answer) window.early = { address: `/api${answer}`, answer: fetch(`/api${answer}`, { headers: { Accept: "application/json" } }).catch(() => {}) };

  // Their code would otherwise wait for the application. The build writes the names of the files, see vite.config.ts.
  const files = JSON.parse(document.currentScript.dataset.pages ?? "{}")[admin ? "admin" : order ? "order" : checkout ? "checkout" : ""] ?? [];
  for (const file of files) {
    if (file.endsWith(".css")) ask("preload", `/${file}`, "style");
    else ask("modulepreload", `/${file}`);
  }
})();
