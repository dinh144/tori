import type { Locale } from "./api";

export function mountCatalogueTools(pathname: string, locale: Locale) {
  const enabled = import.meta.env.VITE_WEBMCP_ENABLED;
  if (enabled !== "true" || !("modelContext" in document)) return;
  let active = true;
  let dispose: (() => void) | undefined;
  void import("./webmcp").then(({ registerCatalogueTools }) => {
    if (active) dispose = registerCatalogueTools(pathname, locale, enabled);
  }).catch(() => {});
  return () => { active = false; dispose?.(); };
}
