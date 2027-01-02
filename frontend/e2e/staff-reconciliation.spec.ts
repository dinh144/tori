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
    const requestedStores: (string | null)[] = [];
    await page.route((url) => url.pathname === "/api/admin/reconciliation", (route) => {
      const query = new URL(route.request().url()).searchParams;
      requestedStores.push(query.get("store_id"));
      const scoped = query.get("period") === "12w" && query.get("store_id") === "1" && query.get("demo") === "false";
      return route.fulfill({ json: {
        first_day: "2026-11-26", last_day: "2026-12-25", has_demo: true,
        currencies: [{
          currency: "VND", card_minor: scoped ? 245_000 : 450_000, cash_minor: 0, bank_minor: 0, refunded_minor: 0, net_minor: scoped ? 245_000 : 450_000,
          differences: [{
            order_id: orderId, amount_minor: null, reason: "order_stripe",
            actual: { amount_minor: 975, currency: "USD" },
            expected: { amount_minor: 1_000, currency: "VND" },
          }],
        }, { currency: "USD", card_minor: 1200, cash_minor: 0, bank_minor: 0, refunded_minor: 0, net_minor: 1200, differences: [] }],
      } });
    });
    await page.goto("/admin/reconciliation?store_id=987654");
    await expect(page.locator("html")).toHaveAttribute("data-theme", colorScheme);
    await expect(page.getByRole("heading", { name: en ? "Payment reconciliation" : "Đối soát thanh toán" })).toBeVisible();
    const store = page.getByRole("combobox", { name: en ? "Store" : "Cửa hàng" });
    await expect(page.getByRole("alert")).toContainText(en ? "The selected store could not be found" : "Không tìm thấy cửa hàng đã chọn");
    await expect(store).toHaveValue("987654");
    expect(requestedStores).toEqual([]);
    await page.getByRole("combobox", { name: en ? "Period" : "Kỳ" }).selectOption("12w");
    await store.selectOption("1");
    await expect(page.getByRole("region", { name: "USD" })).toContainText(en ? "12.00" : "12,00");
    const demo = page.getByRole("switch", { name: en ? "Include demo orders" : "Tính cả đơn mẫu" });
    await demo.press("Space");
    await expect(demo).not.toBeChecked();
    await expect(page.getByRole("region", { name: "VND" })).toContainText(en ? "245,000" : "245.000");
    await expect(page.getByRole("link", { name: en ? "View differences" : "Xem chênh lệch" })).toHaveAttribute("href", "#reconcile-differences-VND");
    await expect(page.getByText(en ? "Each store that handles an order includes its full value." : "Mỗi cửa hàng xử lý đơn đều được tính toàn bộ giá trị đơn.")).toBeHidden();
    const difference = page.getByRole("listitem").filter({ hasText: en ? "Card capture differs from the order" : "Tiền thẻ lệch so với đơn hàng" });
    await expect(difference).toContainText(en ? "Actual" : "Thực tế");
    await expect(difference).toContainText(en ? "$9.75" : "9,75");
    await expect(difference).toContainText(en ? "Expected" : "Dự kiến");
    await expect(difference).toContainText(en ? "₫1,000" : "1.000");
    expect(requestedStores).not.toContain("987654");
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
    await expect(page.getByRole("heading", { name: role === "customer" ? "Khu vực dành cho nhân viên" : "Bạn không có quyền truy cập" })).toBeVisible();
    if (role === "customer") {
      await expect(page.getByRole("link", { name: "Về tài khoản" })).toHaveAttribute("href", "/account");
    }
    await expect(page.getByRole("heading", { name: "Đối soát thanh toán" })).toHaveCount(0);
    expect(requested).toBe(false);
  });
}
