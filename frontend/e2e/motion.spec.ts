import { expect, test, type Page } from "@playwright/test";

function errors(page: Page) {
  const found: string[] = [];
  page.on("console", (message) => {
    // The checkout asks for the points of a signed-in buyer; a guest gets 401.
    if (message.type() === "error" && !(message.text().includes("401") && message.location().url.endsWith("/api/me/rewards"))) found.push(message.text());
  });
  page.on("pageerror", (error) => found.push(error.message));
  return found;
}
const fits = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth);
/** Counts the movements that src/reflow.tsx starts. */
const watchMoves = (page: Page) => page.addInitScript(() => {
  Object.assign(window, { glides: 0 });
  const animate = Element.prototype.animate;
  Element.prototype.animate = function (...args) { (window as unknown as { glides: number }).glides += 1; return animate.apply(this, args); };
});
const glides = (page: Page) => page.evaluate(() => (window as unknown as { glides: number }).glides);

test("a filter lets the products that stay glide to their new places", async ({ page }) => {
  const found = errors(page);
  await watchMoves(page);
  await page.goto("/bikes");
  const tiles = page.locator(".shop-list > li");
  await expect(tiles.nth(8)).toBeAttached();
  const all = await tiles.count();
  expect(await glides(page)).toBe(0);
  await page.locator(".wheel-items").getByRole("button", { name: "Đường trường" }).click();
  await expect.poll(() => tiles.count()).toBeLessThan(all);
  expect(await glides(page)).toBeGreaterThan(0);
  expect(await fits(page)).toBe(true);
  expect(found).toEqual([]);
});

test("the basket never hides a price while a line leaves", async ({ page }) => {
  const found = errors(page);
  await watchMoves(page);
  for (const slug of ["wahoo-rpm-cadence-sensor", "giant-recon-hl-900"]) {
    await page.goto(`/gear/${slug}`);
    await page.getByRole("button", { name: "Thêm vào giỏ (không lắp đặt)" }).click();
    await expect(page.getByText("Đã thêm vào giỏ hàng.")).toBeVisible();
  }
  await page.goto("/cart");
  const lines = page.locator(".cart-line");
  await expect(lines).toHaveCount(2);
  await lines.first().getByRole("button", { name: /^Xóa/ }).click();
  await expect(lines).toHaveCount(1);
  expect(await glides(page)).toBeGreaterThan(0);
  expect(await page.locator(".cart-deal > strong").evaluate((price) => getComputedStyle(price).opacity)).toBe("1");
  await expect(page.locator(".cart-deal > strong")).toContainText("₫");
  expect(await fits(page)).toBe(true);
  expect(found).toEqual([]);
});

test("a field holds still while someone types in checkout, with the motion on", async ({ page }) => {
  const found = errors(page);
  await page.goto("/gear/wahoo-rpm-cadence-sensor");
  await page.getByRole("button", { name: "Thêm vào giỏ (không lắp đặt)" }).click();
  await expect(page.getByText("Đã thêm vào giỏ hàng.")).toBeVisible();
  await page.goto("/cart");
  await page.getByRole("link", { name: "Tiếp tục thanh toán" }).click();
  // The first key comes while the step is still rolling in.
  const name = page.getByRole("textbox", { name: "Họ và tên" });
  await name.focus();
  await page.keyboard.type("Nguyễn");
  await expect.poll(() => page.locator(".checkout-page, .checkout-page > form").evaluateAll((items) => items.flatMap((item) => item.getAnimations()).length)).toBe(0);
  const place = await name.boundingBox();
  await page.evaluate(() => {
    const moves: string[] = [];
    Object.assign(window, { moves });
    addEventListener("animationstart", (event) => moves.push(event.animationName));
  });
  await page.keyboard.type(" Văn Thử", { delay: 60 });
  await expect(name).toHaveValue("Nguyễn Văn Thử");
  await expect(name).toBeFocused();
  expect(await name.boundingBox()).toEqual(place);
  expect(await page.evaluate(() => (window as unknown as { moves: string[] }).moves)).toEqual([]);
  // A wrong field answers at once, in full view.
  await page.getByRole("button", { name: "Tiếp tục", exact: true }).click();
  const alert = page.getByRole("alert").first();
  await expect(alert).toBeVisible();
  expect(await alert.evaluate((element) => getComputedStyle(element).opacity)).toBe("1");
  await page.getByRole("textbox", { name: "Email" }).fill("buyer@example.test");
  await page.getByRole("textbox", { name: "Điện thoại" }).fill("0900000000");
  await page.getByRole("button", { name: "Tiếp tục", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Nhận hàng" })).toBeFocused();
  expect(await fits(page)).toBe(true);
  expect(found).toEqual([]);
});

test("reduced motion leaves the customer pages still", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  for (const path of ["/bikes", "/cart", "/account/login"]) {
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    expect(await page.evaluate(() => document.getAnimations().filter((animation) => animation.playState === "running").length)).toBe(0);
  }
});
