import { expect, test } from "@playwright/test";

const orderId = "e0af9251-d199-4575-b2ca-59a20ae39ab2";
const key = "confirm_order:" + orderId;
const pagePath = "/admin/mail-failures";
const apiPath = "/api" + pagePath;

for (const width of [390, 1440]) {
  for (const colorScheme of ["light", "dark"] as const) {
    test("queue failed mail by keyboard at " + width + " in " + colorScheme, async ({ page }) => {
      const en = width === 1440;
      await page.setViewportSize({ width, height: width === 390 ? 844 : 900 });
      await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
      await page.addInitScript((locale) => localStorage.setItem("tori-locale", locale), en ? "en" : "vi");
      await page.route("**/api/me", (route) => route.fulfill({ json: { email: "admin@example.test", role: "admin" } }));
      const row = { key, kind: "confirm_order", attempts: 5, order_id: orderId, time: "2026-12-22T06:00:00Z", can_retry: true, maybe_sent: false, provider_skips: false };
      let retryCount = 0;
      await page.route((url) => url.pathname === apiPath, (route) => route.fulfill({ json: { rows: retryCount ? [] : [row], more: false } }));
      await page.route("**" + apiPath + "/retry", async (route) => {
        expect(route.request().method()).toBe("POST");
        expect(route.request().postDataJSON()).toEqual({ key, attempts: 5, may_send_twice: false });
        retryCount++;
        await route.fulfill({ status: 204 });
      });
      await page.goto(pagePath);
      await expect(page.getByRole("heading", { level: 1, name: en ? "Failed email" : "Thư gửi thất bại" })).toBeVisible();
      const order = page.getByRole("listitem").filter({ hasText: en ? "Order confirmation" : "Xác nhận đơn hàng" });
      await expect(order).toContainText(en ? "Attempts 5" : "Số lần thử 5");
      await expect(order.locator("time")).toHaveAttribute("datetime", row.time);
      await expect(order.getByRole("link")).toHaveAttribute("href", "/admin/orders/" + orderId);
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
      const retry = page.getByRole("button", { name: en ? "Queue retry" : "Xếp hàng gửi lại" });
      await order.getByRole("link").focus();
      await page.keyboard.press("Tab");
      await expect(retry).toBeFocused();
      await page.keyboard.press("Enter");
      await expect(page.getByText(en ? "Queued for another delivery attempt." : "Đã xếp hàng để gửi lại.")).toBeVisible();
      await expect(order).toHaveCount(0);
      await expect(page.getByText(en ? "No failed email" : "Không có thư gửi thất bại", { exact: true })).toBeVisible();
      expect(retryCount).toBe(1);
    });
  }
}

for (const en of [true, false]) {
  test("mail that may have arrived is sent again only after a warning, " + (en ? "en" : "vi"), async ({ page }) => {
    await page.addInitScript((locale) => localStorage.setItem("tori-locale", locale), en ? "en" : "vi");
    await page.route("**/api/me", (route) => route.fulfill({ json: { email: "admin@example.test", role: "admin" } }));
    const row = { key, kind: "confirm_order", attempts: 1, order_id: null, time: "2026-12-22T06:00:00Z", can_retry: true, maybe_sent: true, provider_skips: false };
    await page.route((url) => url.pathname === apiPath, (route) => route.fulfill({ json: { rows: [row], more: false } }));
    const sent: unknown[] = [];
    await page.route("**" + apiPath + "/retry", async (route) => {
      sent.push(route.request().postDataJSON());
      await route.fulfill({ status: 204 });
    });
    await page.goto(pagePath);
    await expect(page.getByText(en ? "May have been sent." : "Chưa rõ đã gửi hay chưa.")).toBeVisible();
    const again = en ? "Send again anyway" : "Vẫn gửi lại";
    await page.getByRole("button", { name: again }).click();
    const dialog = page.getByRole("alertdialog");
    await expect(dialog).toContainText(en ? "may get it twice" : "có thể nhận hai thư");
    expect(sent).toEqual([]);
    await dialog.getByRole("button", { name: again }).click();
    await expect(page.getByText(en ? "Queued for another delivery attempt." : "Đã xếp hàng để gửi lại.")).toBeVisible();
    expect(sent).toEqual([{ key, attempts: 1, may_send_twice: true }]);
  });
}

test("mail the provider would skip shows why and has no retry", async ({ page }) => {
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "admin@example.test", role: "admin" } }));
  const row = { key, kind: "confirm_order", attempts: 1, order_id: null, time: "2026-12-22T06:00:00Z", can_retry: false, maybe_sent: false, provider_skips: true };
  await page.route((url) => url.pathname === apiPath, (route) => route.fulfill({ json: { rows: [row], more: false } }));
  await page.goto(pagePath);
  await expect(page.getByText("dịch vụ thư đang dùng bỏ qua")).toBeVisible();
  await expect(page.getByRole("button", { name: "Xếp hàng gửi lại" })).toHaveCount(0);
});

test("staff cannot open failed mail or request its data", async ({ page }) => {
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "staff@example.test", role: "staff" } }));
  const requests: string[] = [];
  page.on("request", (request) => {
    if (new URL(request.url()).pathname.startsWith(apiPath)) requests.push(request.url());
  });
  await page.goto(pagePath);
  await expect(page.getByRole("heading", { level: 1, name: "Bạn không có quyền truy cập" })).toBeVisible();
  expect(requests).toEqual([]);
});

test("staff can return to orders after retrying an unavailable profile lookup", async ({ page }) => {
  let available = false;
  await page.route("**/api/me", (route) => available
    ? route.fulfill({ json: { role: "staff", email: "staff@example.test" } })
    : route.fulfill({ status: 503 }));
  await page.goto(pagePath);
  await expect(page.getByRole("alert")).toContainText("Không kiểm tra được tài khoản");
  await expect(page.getByRole("heading", { name: "Bạn không có quyền truy cập" })).toHaveCount(0);
  available = true;
  await page.getByRole("button", { name: "Thử lại" }).press("Enter");
  await expect(page.getByRole("heading", { name: "Bạn không có quyền truy cập" })).toBeVisible();
  await page.getByRole("link", { name: "Về đơn hàng" }).press("Enter");
  await expect(page).toHaveURL(/orders$/);
});
