import type { Page } from "@playwright/test";

export async function watchCues(page: Page) {
  await page.addInitScript(() => {
    const start = OscillatorNode.prototype.start;
    OscillatorNode.prototype.start = function (when) {
      start.call(this, when);
      const root = document.documentElement;
      root.dataset.soundCues = String(Number(root.dataset.soundCues ?? 0) + 1);
    };
  });
  return () => page.locator("html").evaluate((root) => Number(root.dataset.soundCues ?? 0));
}
