import { expect, test } from "@playwright/test";
import { painted } from "./painted";

const pictures = async (page: import("@playwright/test").Page, name: string, project: string, info: import("@playwright/test").TestInfo) => {
  const directory = process.env.TORI_HOME_SCREENSHOTS;
  for (const theme of ["light", "dark"] as const) {
    await page.evaluate((value) => { document.documentElement.dataset.theme = value; }, theme);
    const file = `${name}-${project}-${theme}.png`;
    await painted(page);
    await page.screenshot({ path: directory ? `${directory}/${file}` : info.outputPath(file), animations: "disabled" });
  }
  await page.evaluate(() => { document.documentElement.dataset.theme = "light"; });
};

test("shows the brand once on lists and product pages", async ({ page }, info) => {
  await page.goto("/bikes");
  const title = "Trek FX 2 Gen 4";
  const tile = page.getByRole("link", { name: `Xem xe ${title}`, exact: true });
  await expect(tile.getByRole("heading", { name: title, exact: true })).toBeVisible();
  await expect(tile.getByRole("img", { name: /Trek/ })).toHaveCount(0);
  await tile.scrollIntoViewIfNeeded();
  await pictures(page, "brand-list", info.project.name, info);
  await page.goto("/bikes/trek-fx-2-gen-4");
  const mark = page.locator(".product-maker .brand-mark img");
  await expect(mark).toHaveAttribute("src", "/brands/trek.svg");
  await expect.poll(() => mark.evaluate((image: HTMLImageElement) => image.naturalWidth)).toBeGreaterThan(0);
  await pictures(page, "brand-product", info.project.name, info);
  await page.goto("/gear/bell-sidetrack-2");
  await expect(page.locator(".product-maker .brand-mark")).toHaveText("Bell");
});

test("marks the step of the checkout and the ones done", async ({ page }, info) => {
  await page.goto("/gear/wahoo-rpm-cadence-sensor");
  await page.getByRole("button", { name: /Thêm vào giỏ/ }).click();
  await expect(page.getByRole("button", { name: "Giỏ hàng (1)", exact: true })).toBeVisible();
  await page.goto("/checkout");
  const steps = page.locator(".checkout-steps li");
  await expect(steps).toHaveCount(3);
  await expect(steps.nth(0)).toHaveAttribute("aria-current", "step");
  await pictures(page, "steps-1", info.project.name, info);
  await page.getByRole("textbox", { name: "Họ và tên" }).fill("Browser Buyer");
  await page.getByRole("textbox", { name: "Email" }).fill("buyer@example.test");
  await page.getByRole("textbox", { name: "Điện thoại" }).fill("0900000000");
  await page.getByRole("button", { name: "Tiếp tục", exact: true }).click();
  await expect(steps.nth(1)).toHaveAttribute("aria-current", "step");
  await expect(steps.nth(0)).toHaveText("✓Liên hệ (đã xong)");
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(await page.evaluate(() => innerWidth));
  await pictures(page, "steps-2", info.project.name, info);
});
