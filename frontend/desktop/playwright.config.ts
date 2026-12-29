import { defineConfig } from "@playwright/test";

const port = 18911;
const origin = `http://127.0.0.1:${port}`;

export default defineConfig({
  testDir: ".",
  outputDir: "../test-results/counter",
  use: { baseURL: origin },
  webServer: { command: `cd .. && ./node_modules/.bin/vite build --mode counter && exec ./node_modules/.bin/vite preview --mode counter --host 127.0.0.1 --port ${port} --strictPort`, url: origin },
});
