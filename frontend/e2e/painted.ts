import { expect, type Page } from "@playwright/test";

/**
 * Wait for the page's first frame. Chromium refuses a screenshot before it, and text checks and fill() pass without one
 * (microsoft/playwright#44327). An observer, because page.clock replaces performance.getEntriesByType with an empty list.
 * No 5 s limit, only the test's own: on CI the software drawing of a 3D scene can block a painted page for longer, and a screenshot waits as long.
 */
export async function painted(page: Page) {
  await expect.poll(() => page.evaluate(() => new Promise<number>((resolve) => {
    new PerformanceObserver((list) => resolve(list.getEntries().length)).observe({ type: "paint", buffered: true });
  })), { message: "the page's first paint", timeout: 0 }).toBeGreaterThan(0);
}
