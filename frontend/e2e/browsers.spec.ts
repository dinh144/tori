import { expect, test } from "@playwright/test";

// Places where Safari once differed. CI runs them in Chromium; for the others start them with browserName "webkit" or "firefox".

for (const path of ["/bikes", "/riding-gear", "/search?q=giant"]) test(`the photo of a product is as wide as its tile on ${path}`, async ({ page }) => {
  await page.goto(path);
  await expect(page.locator(".shop-tile").first()).toBeVisible();
  const wider = await page.locator(".shop-tile").evaluateAll((tiles) => tiles.filter((tile) =>
    Math.abs(tile.querySelector(".shop-photo")!.getBoundingClientRect().width - tile.getBoundingClientRect().width) > 1).length);
  expect(wider).toBe(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0);
});

test("the two price fields of the filter sheet stand side by side under their title", async ({ page, isMobile }) => {
  test.skip(!isMobile, "the sheet is for phones");
  await page.goto("/bikes");
  await page.getByRole("button", { name: /^Bộ lọc/ }).click();
  const price = page.getByRole("dialog", { name: "Lọc xe đạp" }).getByRole("group", { name: "Giá (VND)" });
  await expect(price).toBeVisible();
  const [title, from, to] = await price.evaluate((group) => [group.querySelector("legend")!, ...group.querySelectorAll("input")].map((part) => {
    const { top, bottom } = part.getBoundingClientRect();
    return { top: Math.round(top), bottom: Math.round(bottom) };
  }));
  expect(from.top).toBe(to.top);
  expect(title.bottom).toBeLessThanOrEqual(from.top);
});

test("an open product video leaves the page as wide as the screen", async ({ page }) => {
  await page.route("**/api/bikes/giant-escape-disc-2?*", async (route) => {
    const response = await route.fetch();
    const video = { provider: "self", embed_url: "/videos/clip.mp4", source_url: "/videos/clip.mp4", title: "Clip", poster_path: null, rights_record: "Test" };
    await route.fulfill({ response, json: { ...await response.json(), video } });
  });
  await page.route("**/videos/clip.mp4", (route) => route.fulfill({ path: "src/film/film-phone.mp4", contentType: "video/mp4" }));
  await page.goto("/bikes/giant-escape-disc-2");
  await page.getByRole("button", { name: /Video hãng/ }).click();
  await expect(page.locator(".product-video")).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0);
});

test("the arrow keys show which colour has the focus", async ({ page }) => {
  await page.goto("/bikes/trek-marlin-6-gen-3");
  const colours = page.locator('input[name="product-finish"]');
  await colours.and(page.locator(":checked")).focus();
  await page.keyboard.press("ArrowDown");
  const purple = colours.and(page.locator('[value="Purple"]'));
  await expect(purple).toBeChecked();
  await expect(purple).toBeFocused();
  await expect(purple.locator("xpath=..")).toHaveCSS("outline-style", "solid");
});
