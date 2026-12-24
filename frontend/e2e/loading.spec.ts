import { expect, test, type Page } from "@playwright/test";

const product = "/bikes/giant-defy-advanced-2";

/** Sums the layout shifts of a slow visit, without the ones that follow the visitor's own input. */
async function layoutShift(page: Page, path: string) {
  await page.addInitScript(() => {
    const shifts: { value: number; nodes: string[] }[] = [];
    Object.assign(window, { shifts });
    new PerformanceObserver((list) => {
      for (const entry of list.getEntries() as (PerformanceEntry & { value: number; hadRecentInput: boolean; sources: { node?: Element }[] })[]) {
        if (!entry.hadRecentInput) shifts.push({ value: entry.value, nodes: entry.sources.map(({ node }) => node?.outerHTML?.slice(0, 80) ?? "?") });
      }
    }).observe({ type: "layout-shift", buffered: true });
  });
  await page.route("**/api/**", async (route) => { await new Promise((resolve) => setTimeout(resolve, 400)); await route.continue(); });
  await page.route(/\.(webp|jpe?g|png)(\?|$)/, async (route) => { await new Promise((resolve) => setTimeout(resolve, 700)); await route.continue(); });
  await page.goto(path);
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await page.waitForLoadState("networkidle");
  return page.evaluate(() => (window as unknown as { shifts: { value: number; nodes: string[] }[] }).shifts);
}

for (const path of ["/bikes", "/riding-gear", product, "/stores", "/workshop", "/journal", "/compare"]) {
  test(`${path} does not jump while it loads`, async ({ page }) => {
    const shifts = await layoutShift(page, path);
    expect(shifts.reduce((total, { value }) => total + value, 0), JSON.stringify(shifts, null, 1)).toBeLessThan(0.1);
  });
}

test("home, list and product load no code of the account, checkout, admin, bench or 3D pages", async ({ page }) => {
  const scripts: string[] = [];
  page.on("request", (request) => { if (request.resourceType() === "script") scripts.push(new URL(request.url()).pathname); });
  const other = /\/assets\/(admin|account|checkout|customer-order|card-confirmation|payment-confirmation|ride-bench|bench-scene|three|GLTFLoader|model-scene|events-|ar-|support|workshop|launch|journal|provinces)/;
  // The Strive has no 3D model yet; a bike with one loads the 3D viewer by itself.
  for (const path of ["/", "/bikes", "/bikes/canyon-strive-on-cfr"]) {
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await page.waitForLoadState("networkidle");
  }
  expect(scripts.length).toBeGreaterThan(0);
  expect(scripts.filter((path) => other.test(path))).toEqual([]);
  await page.goto("/account/login");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  expect(scripts.some((path) => /\/assets\/account-/.test(path))).toBe(true);
});

test("a page whose file is gone after a new release offers a reload instead of a white page", async ({ page }) => {
  await page.goto("/cart");
  await page.route("**/assets/launch-*.js", (route) => route.fulfill({ status: 404, body: "" }));
  await page.evaluate(() => { Object.assign(window, { sameDocument: true }); });
  await page.getByRole("contentinfo").getByRole("link", { name: "Bình chọn" }).click();
  await expect(page.getByRole("alert").getByRole("heading", { name: "Không tải được trang này." })).toBeVisible();
  // The rest of the shop still works without a reload.
  await page.getByRole("banner").getByRole("link", { name: /Tori/ }).first().click();
  await expect(page).toHaveURL("/");
  await expect(page.getByRole("alert")).toHaveCount(0);
  expect(await page.evaluate(() => "sameDocument" in window)).toBe(true);
  await page.getByRole("contentinfo").getByRole("link", { name: "Bình chọn" }).click();
  await page.unroute("**/assets/launch-*.js");
  await page.getByRole("button", { name: "Tải lại trang" }).click();
  await expect(page).toHaveURL(/\/launch$/);
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await expect(page.getByRole("alert")).toHaveCount(0);
});

test("the first screen of a product shows its price and the buy button", async ({ page }, testInfo) => {
  await page.goto(product);
  const buy = page.getByRole("button", { name: "Thêm vào giỏ", exact: true });
  await expect(buy).toBeVisible();
  const { height } = page.viewportSize()!;
  for (const part of [page.locator(".price").first(), buy]) {
    const box = (await part.boundingBox())!;
    expect(box.y).toBeGreaterThanOrEqual(0);
    expect(box.y + box.height).toBeLessThanOrEqual(height);
  }
  await page.screenshot({ path: testInfo.outputPath("product-first-screen.png"), animations: "disabled" });
});
