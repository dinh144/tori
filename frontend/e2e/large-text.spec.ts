import { expect, test, type Page } from "@playwright/test";
import type { Cart } from "../src/api";

/** The browser's own default text size, which rem sizes and em media queries follow. */
async function doubleText(page: Page) {
  const browser = await page.context().newCDPSession(page);
  await browser.send("Page.enable");
  await browser.send("Page.setFontSizes", { fontSizes: { standard: 32, fixed: 26 } });
}

/** The controls outside the window, left or right. */
const cut = (page: Page, controls: string) => page.locator(controls).evaluateAll((all) => all
  .filter((control) => control.checkVisibility({ visibilityProperty: true }))
  .filter((control) => { const { left, right } = control.getBoundingClientRect(); return left < -1 || right > document.documentElement.clientWidth + 1; })
  .map((control) => control.getAttribute("aria-label") ?? control.textContent));
const sideways = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);

const bikeCart: Cart = {
  checkout_id: "11111111-1111-4111-8111-111111111111", revision: 1,
  usd_rate: null, card_limit_vnd: 50_000_000, services: [],
  lines: [{
    bike_unit_id: null, sku: "large-text-bike", product_slug: "trek-marlin-6-gen-3",
    name_vi: "Trek Marlin 6 Gen 3", name_en: "Trek Marlin 6 Gen 3", options: {},
    quantity: 1, unit_vnd: 16_500_000, unit_usd_minor: null, weight_grams: 15_000,
    includes_bike: true, stock: [{ store_id: 1, available: 5 }],
  }],
};

async function openLargeTextCart(page: Page, width: number, height: number) {
  await page.setViewportSize({ width, height });
  await page.emulateMedia({ reducedMotion: "reduce" });
  await doubleText(page);
  await page.route("**/api/cart", (route) => route.fulfill({ json: bikeCart }));
  await page.goto("/cart");
  await expect(page.locator(".cart-line")).toBeVisible();
  await page.evaluate(() => document.fonts.ready);
}

test("Tab keeps cart controls above the checkout bar at 200% text", async ({ page }) => {
  await openLargeTextCart(page, 1280, 1024);
  await expect(page.locator(".cart-checkout")).toHaveCSS("position", "fixed");
  await page.locator(".cart-line").getByRole("link").focus();
  for (const control of [
    page.getByRole("button", { name: /^Giảm số lượng:/ }),
    page.getByRole("button", { name: /^Tăng số lượng:/ }),
    page.getByRole("button", { name: /^Xóa:/ }),
  ]) {
    await page.keyboard.press("Tab");
    await expect(control).toBeFocused();
    await expect.poll(() => control.evaluate((element) => {
      const { x, y, width, height } = element.getBoundingClientRect();
      return element.contains(document.elementFromPoint(x + width / 2, y + height / 2));
    })).toBe(true);
  }
});

test("chat stays clear of the checkout bar at 200% text", async ({ page }) => {
  await openLargeTextCart(page, 1440, 900);
  const checkout = page.locator(".cart-checkout");
  const chat = page.locator(".chat-open");
  await expect(checkout).toHaveCSS("position", "fixed");
  await expect(chat).toBeVisible();
  const chatBox = (await chat.boundingBox())!;
  expect(chatBox.y + chatBox.height).toBeLessThanOrEqual((await checkout.boundingBox())!.y);
});

for (const { width, height, position } of [
  { width: 360, height: 640, position: "static" },
  { width: 390, height: 844, position: "fixed" },
  { width: 600, height: 844, position: "fixed" },
]) {
  test(`checkout and subtotal text fit at ${width} × ${height} with 200% text`, async ({ page }) => {
    await openLargeTextCart(page, width, height);
    await expect(page.locator(".cart-checkout")).toHaveCSS("position", position);
    expect(await sideways(page)).toBeLessThanOrEqual(0);
    const checkout = page.getByRole("link", { name: "Tiếp tục thanh toán" });
    const subtotal = page.locator(".cart-summary dd.cart-subtotal");
    for (const control of [checkout, subtotal]) {
      expect(await control.evaluate((element) => {
        const text = document.createRange();
        text.selectNodeContents(element);
        const box = element.getBoundingClientRect();
        return [...text.getClientRects()].every(({ left, right }) => left >= box.left - 1 && right <= box.right + 1);
      })).toBe(true);
    }
  });
}

test("with text at 200% the header, the product and the cart stay inside the window", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await doubleText(page);
  await page.goto("/bikes/trek-marlin-6-gen-3");
  await page.getByRole("button", { name: "Thêm vào giỏ", exact: true }).click();
  await expect(page.getByText("Đã thêm vào giỏ hàng.")).toBeVisible();
  expect(await cut(page, ".site-header :is(a, button, select)")).toEqual([]);
  expect(await sideways(page)).toBeLessThanOrEqual(0);
  // A specification keeps room to be read.
  await page.locator(".product-disclosure > summary").first().click();
  expect((await page.locator(".product-facts dd").first().boundingBox())!.width).toBeGreaterThan(100);
  await page.getByRole("button", { name: /^Giỏ hàng/ }).press("Enter");
  await expect(page.getByRole("dialog").getByRole("listitem")).toBeVisible();
  await expect.poll(() => cut(page, ".cart-tray :is(a, button)")).toEqual([]);
  await page.goto("/cart");
  await expect(page.locator(".cart-line")).toBeVisible();
  expect(await cut(page, ".site-header :is(a, button, select), .cart-page :is(a, button), .cart-summary dd")).toEqual([]);
  expect(await sideways(page)).toBeLessThanOrEqual(0);
});

test("the second bike picker and selected price fit at 200% text", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.emulateMedia({ reducedMotion: "reduce" });
  await doubleText(page);
  await page.goto("/compare?bike=trek-fx-2-gen-4");
  await expect(page.getByRole("combobox", { name: "Chọn xe thứ hai" })).toBeVisible();
  await expect(page.locator(".compare-selected .price")).toBeVisible();
  await page.evaluate(() => document.fonts.ready);
  expect(await sideways(page)).toBeLessThanOrEqual(0);
});

test("at 400% zoom no buying bar stays over the page", async ({ page }) => {
  // 1280 by 1024 at 400%.
  await page.setViewportSize({ width: 320, height: 256 });
  await page.goto("/bikes/trek-marlin-6-gen-3");
  await expect(page.locator(".product-buy")).toHaveCSS("position", "static");
  await page.getByRole("button", { name: "Thêm vào giỏ", exact: true }).click();
  await expect(page.getByText("Đã thêm vào giỏ hàng.")).toBeVisible();
  await page.goto("/cart");
  await expect(page.locator(".cart-checkout")).toHaveCSS("position", "static");
  expect(await sideways(page)).toBeLessThanOrEqual(0);
});
