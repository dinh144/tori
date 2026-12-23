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

  // The first picture of the home page; src/film.tsx shows the same file.
  if (location.pathname === "/") {
    const poster = document.createElement("link");
    poster.rel = "preload";
    poster.as = "image";
    poster.fetchPriority = "high";
    poster.href = `/film/film-${matchMedia("(max-aspect-ratio: 1/1)").matches ? "phone" : "wide"}.webp`;
    document.head.append(poster);
  }

  // The bike list and a bike's page wait for this answer, so it is asked for while the application still loads.
  // The address must be the one that src/api.ts asks for.
  const bike = /^\/bikes(\/[^/]+)?$/.exec(location.pathname);
  if (bike && (bike[1] || !location.search)) {
    const link = document.createElement("link");
    link.rel = "preload";
    link.as = "fetch";
    link.crossOrigin = "anonymous";
    link.href = `/api/bikes${bike[1] ?? ""}?${bike[1] ? "" : "limit=100&"}locale=${english ? "en" : "vi"}`;
    document.head.append(link);
  }
})();
