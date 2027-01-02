import { expect, test } from "@playwright/test";

const orderId = "12345678-1234-1234-1234-123456789abc";

for (const colorScheme of ["light", "dark"] as const) {
  test(`reconciliation filters and order links work in ${colorScheme}`, async ({ page }) => {
    const en = colorScheme === "dark";
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
    await page.addInitScript(({ en, colorScheme }) => {
      localStorage.setItem("tori-locale", en ? "en" : "vi");
      localStorage.setItem("tori-admin-theme", colorScheme);
    }, { en, colorScheme });
    await page.route("**/api/me", (route) => route.fulfill({ json: { email: "admin@example.test", role: "admin" } }));
    await page.route("**/api/admin/desk-stores", (route) => route.fulfill({ json: [{ id: 1, name_vi: "Hà Nội", name_en: "Hanoi" }] }));
    await page.route(/\/api\/admin\/reconciliation\?/, (route) => {
      const query = new URL(route.request().url()).searchParams;
      const scoped = query.get("period") === "12w" && query.get("store_id") === "1" && query.get("demo") === "false";
      return route.fulfill({ json: {
        first_day: "2026-11-26", last_day: "2026-12-25", has_demo: true,
        currencies: [{
          currency: "VND", card_minor: scoped ? 245_000 : 450_000, cash_minor: 0, bank_minor: 0, refunded_minor: 0, net_minor: scoped ? 245_000 : 450_000,
          differences: [{ order_id: orderId, amount_minor: -25_000, reason: "order_stripe" }],
        }, { currency: "USD", card_minor: 1200, cash_minor: 0, bank_minor: 0, refunded_minor: 0, net_minor: 1200, differences: [] }],
      } });
    });
    await page.goto("/admin/reconciliation");
    await expect(page.locator("html")).toHaveAttribute("data-theme", colorScheme);
    await expect(page.getByRole("heading", { name: en ? "Payment reconciliation" : "Đối soát thanh toán" })).toBeVisible();
    await expect(page.getByRole("region", { name: "USD" })).toContainText(en ? "12.00" : "12,00");
    await page.getByRole("combobox", { name: en ? "Period" : "Kỳ" }).selectOption("12w");
    await page.getByRole("combobox", { name: en ? "Store" : "Cửa hàng" }).selectOption("1");
    const demo = page.getByRole("switch", { name: en ? "Include demo orders" : "Tính cả đơn mẫu" });
    await demo.press("Space");
    await expect(demo).not.toBeChecked();
    await expect(page.getByRole("region", { name: "VND" })).toContainText(en ? "245,000" : "245.000");
    await expect(page.getByText(en ? "Card capture differs from the order" : "Tiền thẻ lệch so với đơn hàng")).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width);
    const order = page.getByRole("link", { name: en ? "Order 12345678" : "Đơn 12345678" });
    await expect(order).toHaveAttribute("href", `/admin/orders/${orderId}`);
    await order.press("Enter");
    await expect(page).toHaveURL(new RegExp(`/admin/orders/${orderId}$`));
  });
}

for (const role of ["customer", "staff"]) {
  test(`${role} cannot open reconciliation or request its data`, async ({ page }) => {
    await page.route("**/api/me", (route) => route.fulfill({ json: { email: "person@example.test", role } }));
    let requested = false;
    await page.route(/\/api\/admin\/reconciliation\?/, (route) => {
      requested = true;
      return route.fulfill({ status: 403 });
    });
    await page.goto("/admin/reconciliation");
    await expect(page.getByRole("heading", { name: "Bạn không có quyền truy cập" })).toBeVisible();
    await expect(page.getByRole("heading", { name: "Đối soát thanh toán" })).toHaveCount(0);
    expect(requested).toBe(false);
  });
}
