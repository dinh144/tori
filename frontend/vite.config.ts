// @ts-expect-error The project has no Node types.
import { createHash } from "node:crypto";
// @ts-expect-error
import { readdirSync, readFileSync } from "node:fs";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig, loadEnv } from "vite";

export default defineConfig(({ mode, isPreview }) => {
  // The production build passes the host Caddy serves; without it the tags stay relative.
  const site = loadEnv(mode, ".", "TORI_SITE").TORI_SITE ?? "";
  const siteOrigin = !site || site.includes("://") ? site : `https://${site}`;
  const cutouts = createHash("sha256");
  for (const name of readdirSync("public/cutouts").sort()) cutouts.update(name).update(readFileSync(`public/cutouts/${name}`));
  return {
    // Part of every address of a cut-out, see src/cutouts.ts.
    define: { "import.meta.env.VITE_CUTOUTS": JSON.stringify(cutouts.digest("hex").slice(0, 12)) },
    plugins: [react(), tailwindcss(), {
      name: "site-origin",
      transformIndexHtml: (html) => html.replaceAll("%SITE_ORIGIN%", siteOrigin),
    }],
    resolve: { tsconfigPaths: true },
    build: {
      assetsInlineLimit: (filePath) => /\.woff2?$/.test(filePath) ? false : undefined,
    },
    // The browser tests run under the policy that Caddy sends.
    preview: isPreview ? { headers: { "Content-Security-Policy": /Content-Security-Policy "(.+)"/.exec(readFileSync("Caddyfile", "utf8"))![1] } } : undefined,
    server: {
      proxy: { "/api": loadEnv(mode, ".", "TORI_API_").TORI_API_ORIGIN ?? "http://127.0.0.1:8000" },
    },
  };
});
