import { AxeBuilder } from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const slug = "specialized-sirrus-x-2-0";
type Alert = { id: string; sku: string; name_vi: string; name_en: string; options: Record<string, string>; path: string };

/** Every version of the bike is sold out; `alerts` is null for a guest. */
async function soldOut(page: Page, alerts: Alert[] | null, more = {}) {
  await page.route(`**/api/bikes/${slug}?*`, async (route) => {
    const response = await route.fetch();
    const bike = await response.json();
    for (const variant of bike.variants) Object.assign(variant, { available: 0, purchasable: false, ...more });
    await route.fulfill({ response, json: bike });
  });
  const asked: unknown[] = [];
  await page.route("**/api/me/stock-alerts*", async (route) => {
    if (route.request().method() === "GET") return route.fulfill({ json: alerts });
    asked.push(route.request().postDataJSON());
    return route.fulfill({ status: 204 });
  });
  await page.route("**/api/me/stock-alerts/*", async (route) => {
    alerts!.splice(alerts!.findIndex(({ id }) => route.request().url().endsWith(id)), 1);
    return route.fulfill({ status: 204 });
  });
  return asked;
}

async function clean(page: Page) {
  const { violations } = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]).analyze();
  expect(violations.map(({ id, nodes }) => [id, nodes.map(({ html }) => html)])).toEqual([]);
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
}

/** Pictures for the person who reviews, only when a folder is named. */
async function shoot(page: Page, name: string) {
  const folder = process.env.TORI_SHOTS;
  if (!folder) return;
  for (const colorScheme of ["light", "dark"] as const) {
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
    await page.screenshot({ path: `${folder}/${name}-${page.viewportSize()!.width}-${colorScheme}.png` });
  }
}

test("a signed-in customer asks with one click", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  const asked = await soldOut(page, []);
  await page.goto(`/bikes/${slug}`);
  const button = page.getByRole("button", { name: "Báo cho tôi khi có hàng" });
  await button.scrollIntoViewIfNeeded();
  await expect(page.getByLabel("Email nhận tin có hàng lại")).toHaveCount(0);
  await shoot(page, "customer");
  await button.click();
  const done = page.getByText("Chúng tôi sẽ gửi một email khi phiên bản này có hàng lại.");
  await expect(done).toBeFocused();
  expect(asked).toEqual([{ sku: expect.any(String), locale: "vi" }]);
  await clean(page);
});

test("a version without a price takes no requests", async ({ page }) => {
  await soldOut(page, [], { price_vnd: null, price_usd_minor: null });
  await page.goto(`/bikes/${slug}`);
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await expect(page.locator(".product-deal").first()).toBeVisible();
  await expect(page.locator(".stock-alert")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Báo cho tôi khi có hàng" })).toHaveCount(0);
});

test("a guest types an address and is told to confirm it", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  await soldOut(page, null);
  let sent: unknown;
  await page.route("**/api/stock-alerts", (route) => {
    sent = route.request().postDataJSON();
    return route.fulfill({ status: 202, json: { accepted: true } });
  });
  await page.goto(`/bikes/${slug}`);
  const field = page.getByLabel("Email nhận tin có hàng lại");
  await field.scrollIntoViewIfNeeded();
  await clean(page);
  await shoot(page, "guest");
  await field.fill("rider@example.test");
  await field.press("Enter");
  await expect(page.getByText("Hãy mở liên kết trong email chúng tôi vừa gửi")).toBeFocused();
  expect(sent).toEqual({ sku: expect.any(String), email: "rider@example.test" });
  await shoot(page, "guest-sent");
});

test("the link in the email confirms on a press, and the account page cancels", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  const alert = { id: "a1", sku: "S-M", name_vi: "Sirrus X 2.0", name_en: "Sirrus X 2.0", options: { size: "M", finish: "Black" }, path: `/bikes/${slug}?sku=S-M` };
  await soldOut(page, [alert]);
  await page.route("**/api/stock-alerts/confirm", (route) => route.fulfill({ json: alert }));
  await page.goto(`/account/stock-alert#token=${"t".repeat(43)}`);
  await page.getByRole("button", { name: "Xác nhận đăng ký" }).click();
  await expect(page.getByRole("status")).toContainText("Sirrus X 2.0 · M · Black");
  expect(page.url()).not.toContain("token");
  await clean(page);

  let cancelled: unknown;
  await page.route("**/api/stock-alerts/cancel", (route) => {
    cancelled = route.request().postDataJSON();
    return route.fulfill({ status: 204 });
  });
  await page.goto("/");
  await page.goto(`/account/stock-alert#token=${"t".repeat(43)}`);
  const stop = page.getByRole("button", { name: "Hủy yêu cầu" });
  await expect(stop).toBeVisible();
  await page.route("**/api/stock-alerts/confirm", (route) => route.fulfill({ status: 409, json: { detail: { code: "stock_alert_on" } } }));
  await page.getByRole("button", { name: "Xác nhận đăng ký" }).click();
  await expect(page.getByRole("alert")).toContainText("vẫn đang bật");
  await clean(page);
  await stop.click();
  await expect(page.getByRole("status")).toContainText("Đã hủy.");
  expect(cancelled).toEqual({ token: "t".repeat(43) });

  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "rider@example.test", role: "customer" } }));
  await page.route("**/api/me/orders", (route) => route.fulfill({ json: [] }));
  await page.goto("/account");
  const cancel = page.getByRole("button", { name: "Hủy báo tin: Sirrus X 2.0 · M · Black" });
  await cancel.scrollIntoViewIfNeeded();
  await shoot(page, "account");
  await cancel.click();
  await expect(page.getByText("Bạn không chờ tin nào.")).toBeVisible();
  await expect(cancel).toHaveCount(0);
});

test("missing or refused stock proof leads to product search", async ({ page }) => {
  let writes = 0;
  await page.route("**/api/stock-alerts/confirm", (route) => {
    writes++;
    return route.fulfill({ status: 400, json: { detail: { code: "invalid_mail_proof" } } });
  });
  await page.goto("/account/stock-alert");
  const main = page.locator("main");
  const search = main.getByRole("link", { name: "Tìm sản phẩm" });
  await expect(search).toHaveAttribute("href", "/search");
  // The email opens a fresh document.
  await page.goto("about:blank");
  await page.goto(`/account/stock-alert#token=${"t".repeat(43)}`);
  expect(writes).toBe(0);
  await main.getByRole("button", { name: "Xác nhận đăng ký" }).press("Enter");
  await expect(main.getByRole("alert")).toHaveText("Hãy tìm sản phẩm và đăng ký lại.");
  await expect(search).toHaveAttribute("href", "/search");
  await expect(main.getByRole("button", { name: "Hủy yêu cầu" })).toHaveCount(0);
  expect(writes).toBe(1);
});
