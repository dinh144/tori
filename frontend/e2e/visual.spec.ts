import { expect, test } from "@playwright/test";
import { painted } from "./painted";

// The baselines are drawn with CI's Linux fonts, so another machine would only report its own.
test.skip(!process.env.CI, "screenshots are compared on CI only");
test.use({ colorScheme: "light", reducedMotion: "reduce" });

// Calm pages whose words come from the app itself, not from stock, orders or the clock.
for (const [name, path] of [["privacy", "/privacy"], ["sign-in", "/account/login"], ["forgot-password", "/account/forgot"], ["empty-cart", "/cart"]]) {
  test(`${path} looks as before`, async ({ page }, info) => {
    if (name === "privacy" && info.project.name === "desktop") await page.emulateMedia({ colorScheme: "dark" });
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await page.waitForLoadState("networkidle");
    await expect(page.locator("main [data-slot=skeleton]")).toHaveCount(0);
    await page.evaluate(() => document.fonts.ready);
    await painted(page);
    await expect(page).toHaveScreenshot(`${name}.png`, { fullPage: true });
  });
}
