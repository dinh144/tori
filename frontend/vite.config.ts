import { generateThemeCSS } from "@astryxdesign/core/theme";
// @ts-expect-error The project has no Node types.
import { createHash } from "node:crypto";
// @ts-expect-error
import { readdirSync, readFileSync } from "node:fs";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig, loadEnv, type Plugin } from "vite";

import { theme } from "./src/theme";

// Without it Astryx writes the same CSS in the browser, after the first paint.
const themeCss: Plugin = {
  name: "tori-theme-css",
  enforce: "pre",
  resolveId: (id) => id === "virtual:theme.css" ? "\0theme.css" : undefined,
  load: (id) => id === "\0theme.css" ? `@layer astryx-theme {\n${generateThemeCSS(theme).component}\n}`
    // The browser gets the finished theme, not the code that works it out: only plain data, so JSON holds all of it.
    : id.endsWith("/src/theme.ts") ? `export const theme = ${JSON.stringify(theme)}` : undefined,
};

// Three libraries bring far more than the shop uses. These imports get an empty module.
const unused = [
  // The headset emulator of the AR library, 5.7 MB; src/ar.tsx turns it off.
  { id: "./emulate.js", importer: /\/@pmndrs\/xr\// },
  // <Canvas> makes an element of every class in three; src/model-scene.tsx names the ones we use.
  { id: "three", importer: /\/react-three-fiber\.esm\.js$/ },
  // <Theme> writes the CSS of a theme that was not built; ours is built above, so it never calls this.
  { id: "./generateThemeRules.js", importer: /\/theme\/Theme\.js$/, code: "export const generateThemeCSS = undefined, resolvedAdaptationRules = undefined" },
];
const emptied = new Set<object>();
const lean3d: Plugin = {
  name: "tori-lean-3d",
  apply: "build",
  enforce: "pre",
  resolveId(id, importer = "") {
    const found = unused.find((part) => part.id === id && part.importer.test(importer));
    if (!found) return;
    emptied.add(found);
    return `\0nothing:${unused.indexOf(found)}`;
  },
  load: (id) => id.startsWith("\0nothing:") ? unused[Number(id.slice(9))].code ?? "export {}" : undefined,
  // An update of a library can rename its files, and megabytes would come back in silence.
  buildEnd(error) {
    const missed = unused.filter((part) => !emptied.has(part));
    if (!error && missed.length) this.error(`tori-lean-3d no longer finds: ${missed.map(({ id, importer }) => `${id} in ${importer}`).join(", ")}`);
  },
};

export default defineConfig(({ mode, isPreview }) => {
  // The production build passes the host Caddy serves; without it the tags stay relative.
  const site = loadEnv(mode, ".", "TORI_SITE").TORI_SITE ?? "";
  const siteOrigin = !site || site.includes("://") ? site : `https://${site}`;
  const cutouts = createHash("sha256");
  for (const name of readdirSync("public/cutouts").sort()) cutouts.update(name).update(readFileSync(`public/cutouts/${name}`));
  return {
    // Part of every address of a cut-out, see src/cutouts.ts.
    define: { "import.meta.env.VITE_CUTOUTS": JSON.stringify(cutouts.digest("hex").slice(0, 12)) },
    plugins: [react(), tailwindcss(), themeCss, lean3d, {
      name: "site-origin",
      transformIndexHtml: (html) => html.replaceAll("%SITE_ORIGIN%", siteOrigin),
    }],
    resolve: { tsconfigPaths: true },
    build: {
      assetsInlineLimit: (filePath) => /\.woff2?$/.test(filePath) ? false : undefined,
    },
    // The browser tests run under the policies that Caddy sends.
    preview: isPreview ? { headers: Object.fromEntries(["Content-Security-Policy", "Permissions-Policy", "Cross-Origin-Opener-Policy"].map((name) => [name, new RegExp(`${name} "?([^"\n]+)`).exec(readFileSync("Caddyfile", "utf8"))![1]])) } : undefined,
    server: {
      proxy: { "/api": loadEnv(mode, ".", "TORI_API_").TORI_API_ORIGIN ?? "http://127.0.0.1:8000" },
    },
  };
});
