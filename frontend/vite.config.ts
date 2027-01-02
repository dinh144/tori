import { generateThemeCSS } from "@astryxdesign/core/theme";
// @ts-expect-error The project has no Node types.
import { createHash } from "node:crypto";
// @ts-expect-error
import { readdirSync, readFileSync } from "node:fs";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import postcss from "postcss";
import { defineConfig, loadEnv, type Plugin } from "vite";

import { theme } from "./src/theme";

// Browsers keep a style file for a year under its name, and what leanCss leaves in it depends on all of the code.
// Vite names the file before leanCss runs, so the theme below carries this mark into the name.
const code = ["pnpm-lock.yaml", "vite.config.ts", "index.html", ...readdirSync("src", { recursive: true }).map((name: string) => `src/${name}`).sort()]
  .filter((name) => /\.\w+$/.test(name)).reduce((hash, name) => hash.update(name).update(readFileSync(name)), createHash("sha256")).digest("hex").slice(0, 12);

// Without it Astryx writes the same CSS in the browser, after the first paint.
const themeCss: Plugin = {
  name: "tori-theme-css",
  enforce: "pre",
  resolveId: (id) => id === "virtual:theme.css" ? "\0theme.css" : undefined,
  load: (id) => id === "\0theme.css" ? `@layer astryx-theme {\n${generateThemeCSS(theme).component}\n}\n:root { --code: "${code}" }`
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

// Astryx has all its texts in one list per language, for every component there is. A text stays only if the code that ships names it.
const leanWords: Plugin = {
  name: "tori-lean-words",
  apply: "build",
  // Before the files get their names, so a list with other texts is a file with another name.
  renderChunk(code, chunk, _, { chunks }) {
    const isList = (id: string) => id.includes("/i18n/generated-locales/");
    if (!chunk.moduleIds.some(isList)) return;
    const shipped = Object.values(chunks).flatMap(({ modules }) => Object.entries(modules).flatMap(([id, { code }]) => isList(id) || !code ? [] : code));
    const names = new Set(shipped.flatMap((text) => text.match(/@astryx\.[\w.]+/g) ?? []));
    const lean = code.replace(/^\s*"(@astryx\.[\w.]+)": (["'`]).*\2,?\n/gm, (line, name) => names.has(name) ? line : "");
    if (!names.size || lean === code) this.error("tori-lean-words no longer finds the texts of Astryx");
    return { code: lean, map: null };
  },
};

// Astryx brings the styles of every component it has, and Tailwind those of every file in src, used or not.
// A rule in their layers stays only if the finished code names its class; both need whole class names in the code.
const leanCss: Plugin = {
  name: "tori-lean-css",
  apply: "build",
  enforce: "post",
  generateBundle: {
    order: "post",
    handler(_, bundle) {
      const files = Object.values(bundle);
      const page = files.find((file) => file.fileName === "index.html");
      const sheet = files.find((file) => /^assets\/index-[^/]+\.css$/.test(file.fileName));
      if (page?.type !== "asset" || sheet?.type !== "asset") return this.error("tori-lean-css no longer finds the page or its styles");
      const texts = [String(page.source), ...files.flatMap((file) => file.type === "chunk" ? file.code : [])];
      const names = new Set(texts.flatMap((text) => text.split(/[\s"'`]+/)));
      // A name with a quote in it is cut in pieces above, so it stays.
      const used = (name?: string) => !name || names.has(name) || /["'`]/.test(name);
      // The first class is the rule's own. Later ones can be a library's, put together in the browser, as "recharts-" and a part.
      const own = (selector: string) => /^\.((?:\\.|[\w-])+)/.exec(selector)?.[1].replace(/\\(.)/g, "$1");
      const styles = postcss.parse(String(sheet.source));
      styles.each((layer) => {
        if (layer.type !== "atrule" || layer.name !== "layer" || !["astryx-base", "utilities"].includes(layer.params)) return;
        layer.walkRules((rule) => {
          const kept = rule.selectors.filter((selector) => used(own(selector)));
          if (!kept.length) rule.remove();
          else if (kept.length < rule.selectors.length) rule.selectors = kept;
        });
      });
      sheet.source = styles.toString();
    },
  },
};

// The files of the pages that public/theme.js asks for while the application still loads.
const pages = { admin: "/src/admin.tsx", checkout: "/src/checkout.tsx", order: "/src/customer-order.tsx", home: "/src/home.tsx" };
const earlyPages: Plugin = {
  name: "tori-early-pages",
  apply: "build",
  transformIndexHtml: {
    order: "post",
    handler(html, { bundle, chunk }) {
      const files = Object.values(bundle!);
      const lists = Object.entries(pages).map(([page, source]) => {
        const start = files.find((file) => file.type === "chunk" && file.facadeModuleId?.endsWith(source));
        if (!start) throw new Error(`tori-early-pages no longer finds ${source}`);
        const found = new Set([start.fileName]);
        for (const name of found) {
          const file = bundle![name];
          if (file?.type !== "chunk") continue;
          for (const next of [...file.imports, ...file.viteMetadata?.importedCss ?? []]) if (next !== chunk?.fileName) found.add(next);
        }
        return [page, [...found]];
      });
      return html.replace('src="/theme.js"', `src="/theme.js" data-pages='${JSON.stringify(Object.fromEntries(lists))}'`);
    },
  },
};

export default defineConfig(({ mode, isPreview }) => {
  if (mode === "counter") return {
    root: "desktop",
    publicDir: false,
    plugins: [react(), tailwindcss(), themeCss],
    resolve: { tsconfigPaths: true },
    build: { outDir: "../dist-counter", emptyOutDir: true, assetsInlineLimit: 0, target: "safari13" },
  };
  // The production build passes the host Caddy serves; without it the tags stay relative.
  const site = loadEnv(mode, ".", "TORI_SITE").TORI_SITE ?? "";
  const siteOrigin = !site || site.includes("://") ? site : `https://${site}`;
  const cutouts = createHash("sha256");
  for (const name of readdirSync("public/cutouts").sort()) cutouts.update(name).update(readFileSync(`public/cutouts/${name}`));
  return {
    // Part of every address of a cut-out, see src/cutouts.ts.
    define: { "import.meta.env.VITE_CUTOUTS": JSON.stringify(cutouts.digest("hex").slice(0, 12)) },
    plugins: [react(), tailwindcss(), themeCss, lean3d, leanWords, leanCss, earlyPages, {
      name: "site-origin",
      transformIndexHtml: (html) => html.replaceAll("%SITE_ORIGIN%", siteOrigin),
    }],
    resolve: { tsconfigPaths: true, dedupe: ["react", "react-dom"] },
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
