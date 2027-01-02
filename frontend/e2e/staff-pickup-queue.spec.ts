import { expect, test } from "@playwright/test";
import { painted } from "./painted";

const earlier = "fc9aa5b0-6da9-4daf-8a83-56dace17bf45";
const later = "fc9aa5b0-6da9-4daf-8a83-56dace17bf46";
const pending = "fc9aa5b0-6da9-4daf-8a83-56dace17bf47";
const paid = { unpaid_vnd: null, pay_by: null };

for (const [locale, colorScheme] of [["vi", "light"], ["en", "dark"]] as const) {
  test(`pickup queue and stock levels in ${locale} ${colorScheme}`, async ({ page }, testInfo) => {
    const vi = locale === "vi";
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
    await page.addInitScript((language) => localStorage.setItem("tori-locale", language), locale);
    await page.route("**/api/me", (route) => route.fulfill({ json: { email: "staff@example.test", role: "staff" } }));
    await page.route("**/api/admin/desk-stores*", (route) => route.fulfill({ json: [{ id: 1, name_vi: "Hà Nội", name_en: "Hanoi" }] }));
    await page.route((url) => url.pathname === "/api/admin/pickup-queue/1", (route) => route.fulfill({ json: {
      day: "2030-01-03", items: [
        { order_id: earlier, step: "collect", sku: "TEST-A", name: "Test helmet", quantity: 2, state: "ready_to_collect", due_at: "2030-01-03T01:00:00Z", ...paid },
        { order_id: later, step: "collect", sku: "TEST-B", quantity: 1, state: "booked", due_at: "2030-01-03T03:00:00Z", ...paid },
        { order_id: pending, step: "receive", sku: "TEST-C", quantity: 1, state: "in_transit", due_at: null, ...paid },
      ],
    } }));
    await page.route(`**/api/admin/orders/${earlier}`, (route) => route.fulfill({ json: {
      id: earlier, state: "kept", payment_reviews: [], operator_store_id: 1, shipments: [], transfers: [], units: [], returns: [],
      pickup: { store_id: 1, starts_at: "2030-01-03T01:00:00Z", state: "booked" },
    } }));
    await page.route((url) => url.pathname === "/api/admin/stock-balances/1", (route) => {
      const level = new URL(route.request().url()).searchParams.get("level");
      const term = new URL(route.request().url()).searchParams.get("term")?.toLowerCase();
      const items = [
        { sku: "TEST-A", sellable: 0, level: "zero" },
        { sku: "TEST-B", sellable: 2, level: "low", name: "Fizik Kudo MIPS", options: { size: "M", finish: "White" } },
        { sku: "TEST-C", sellable: null, level: "unrecorded" },
      ];
      return route.fulfill({ json: { low_threshold: 2, items: items.filter((item) => (!level || item.level === level) && (!term || item.name?.toLowerCase().includes(term))) } });
    });
    await page.route((url) => url.pathname === "/api/admin/stock/1", (route) => route.fulfill({ json: [
      { sku: "TEST-B", lot: "TEST-LOT", on_hand: 3, held: 1, revision: 2, name: "Fizik Kudo MIPS", options: { size: "M", finish: "White" } },
    ] }));

    const fitsViewport = () => expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await page.goto("/admin/pickup-queue");
    await expect(page.getByRole("heading", { level: 1 })).toHaveText(vi ? "Hàng chờ nhận tại cửa hàng" : "Pickup queue");
    const links = page.getByRole("link", { name: new RegExp(vi ? "Mở đơn hàng" : "Open order") });
    await expect(links).toHaveCount(3);
    for (const [index, id] of [earlier, later, pending].entries()) {
      await expect(links.nth(index)).toHaveAttribute("href", `/admin/orders/${id}`);
    }
    await expect(page.getByText("Test helmet · TEST-A")).toBeVisible();
    await expect(page.getByRole("listitem").filter({ hasText: "Test helmet" })).toContainText(vi ? "Sẵn sàng để nhận" : "Ready to collect");
    await expect(page.getByText("× 2", { exact: false })).toBeVisible();
    await fitsViewport();
    await painted(page);
    await page.screenshot({ path: testInfo.outputPath("pickup-queue.png"), fullPage: true });
    await links.first().focus();
    await links.first().press("Enter");
    await expect(page.getByRole("button", { name: vi ? "Xác nhận đã nhận hàng" : "Mark collected" })).toBeVisible();

    const menu = page.getByRole("button", { name: vi ? "Mở menu" : "Open menu" });
    if (await menu.isVisible()) await menu.click();
    await page.getByRole("link", { name: vi ? "Kho hàng" : "Inventory" }).click();
    await expect(page.getByRole("row").filter({ hasText: "TEST-A" })).toContainText(vi ? "Hết hàng có thể bán" : "Zero sellable stock");
    await expect(page.getByRole("row").filter({ hasText: "TEST-A" }).getByText("0", { exact: true })).toBeVisible();
    await expect(page.getByRole("row").filter({ hasText: "TEST-C" }).getByText(vi ? "Chưa ghi nhận" : "Unrecorded", { exact: true })).toBeVisible();
    const search = page.getByRole("searchbox", { name: vi ? "Tìm theo tên hoặc mã hàng" : "Find by name or SKU" });
    await search.fill("kudo");
    await expect(page.getByText("TEST-A", { exact: true })).toHaveCount(0);
    await expect(page.getByText("TEST-B", { exact: true })).toBeVisible();
    await search.clear();
    await fitsViewport();
    await page.screenshot({ path: testInfo.outputPath("stock-balances.png"), fullPage: true });
    await page.getByLabel(vi ? "Mức tồn kho" : "Stock level").selectOption("low");
    await expect(page.getByRole("row").filter({ hasText: "TEST-B" })).toContainText(vi ? "Sắp hết hàng" : "Low stock");
    await expect(page.getByText("TEST-A", { exact: true })).toHaveCount(0);
    const goods = vi ? "Cỡ M, White" : "Size M, White";
    await expect(page.getByRole("row").filter({ hasText: "TEST-B" })).toContainText(`Fizik Kudo MIPS · ${goods}`);
    const lot = page.getByRole("button", { name: vi ? "Xem lô TEST-B" : "View lots TEST-B" });
    await lot.focus();
    await lot.press("Enter");
    const details = page.getByRole("region", { name: "TEST-B", exact: true });
    await expect(details.getByRole("heading", { name: "TEST-B" })).toBeFocused();
    await expect(details.getByText("TEST-LOT", { exact: true })).toBeVisible();
    await expect(details).toContainText(`Fizik Kudo MIPS · ${goods}`);
    await expect(lot).toBeVisible({ visible: testInfo.project.name === "desktop" });
    await details.getByRole("button", { name: vi ? "Về danh sách" : "Back to inventory" }).press("Enter");
    await expect(lot).toBeFocused();
    await expect(page.getByLabel(vi ? "Mức tồn kho" : "Stock level")).toHaveValue("low");
  });
}

for (const [locale, colorScheme] of [["vi", "dark"], ["en", "light"]] as const) {
  test(`cash row unpaid, paid and expired in ${locale} ${colorScheme}`, async ({ page }, testInfo) => {
    const vi = locale === "vi";
    await page.emulateMedia({ colorScheme, reducedMotion: "reduce" });
    await page.addInitScript((language) => localStorage.setItem("tori-locale", language), locale);
    await page.route("**/api/me", (route) => route.fulfill({ json: { email: "staff@example.test", role: "staff" } }));
    await page.route("**/api/admin/desk-stores*", (route) => route.fulfill({ json: [{ id: 1, name_vi: "Hà Nội", name_en: "Hanoi" }] }));
    const row = { order_id: earlier, step: "collect", sku: "TEST-A", quantity: 1, state: "booked", due_at: "2030-01-03T01:00:00Z" };
    let items: object[] = [{ ...row, unpaid_vnd: 6500125, pay_by: "2030-01-04T02:00:00Z" }];
    await page.route((url) => url.pathname === "/api/admin/pickup-queue/1", (route) => route.fulfill({ json: { day: "2030-01-03", items } }));
    await page.route(`**/api/admin/orders/${earlier}`, (route) => route.fulfill({ json: {
      id: earlier, state: "kept", payment_reviews: [], operator_store_id: 1, shipments: [], transfers: [], units: [], returns: [],
      pickup: { store_id: 1, starts_at: "2030-01-03T01:00:00Z", state: "booked" }, cash: { state: "cash_due", amount_minor: 4250000 },
    } }));

    const collected = page.getByRole("heading", { name: vi ? "Xác nhận đã nhận hàng" : "Mark collected" });
    const unpaid = page.getByText(vi ? "Chưa thanh toán" : "Unpaid", { exact: true });
    const refresh = page.getByRole("button", { name: vi ? "Tải lại" : "Refresh" });
    await page.goto("/admin/pickup-queue");
    await expect(unpaid).toBeVisible();
    await expect(page.getByRole("heading", { name: vi ? "Thu tiền rồi giao hàng" : "Take payment, then hand over" })).toBeVisible();
    await expect(page.getByText(vi ? "Phải thu tiền trước khi giao hàng." : "Take payment before handing over the items.")).toBeVisible();
    await expect(page.getByText(/6[.,]500[.,]125/)).toBeVisible();
    await expect(page.locator('time[datetime="2030-01-04T02:00:00Z"]')).toBeVisible();
    await expect(collected).toHaveCount(0);
    await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
    await painted(page);
    await page.screenshot({ path: testInfo.outputPath("cash-unpaid.png"), fullPage: true });
    const link = page.getByRole("link", { name: vi ? "Mở đơn hàng" : "Open order" });
    await expect(link).toHaveAttribute("href", `/admin/orders/${earlier}`);
    await link.click();
    await expect(page.getByRole("heading", { name: vi ? "Nhận tại cửa hàng" : "Pickup", exact: true })).toBeVisible();
    await expect(page.getByRole("button", { name: vi ? "Xác nhận đã nhận hàng" : "Mark collected" })).toHaveCount(0);

    await page.goBack();
    items = [{ ...row, ...paid }];
    await refresh.click();
    await expect(collected).toBeVisible();
    await expect(unpaid).toHaveCount(0);

    items = [];
    await refresh.click();
    await expect(page.getByText(vi ? "Hôm nay không có việc nhận hàng đang chờ." : "No pickup work pending today.")).toBeVisible();
  });
}

test("a queue read failure retries the selected store", async ({ page }) => {
  await page.route("**/api/me", (route) => route.fulfill({ json: { email: "staff@example.test", role: "staff" } }));
  await page.route("**/api/admin/desk-stores*", (route) => route.fulfill({ json: [{ id: 7, name_vi: "Hà Nội", name_en: "Hanoi" }] }));
  let attempts = 0;
  await page.route("**/api/admin/pickup-queue/7?*", (route) => ++attempts === 1
    ? route.fulfill({ status: 503, json: {} }) : route.fulfill({ json: { day: "2027-01-02", items: [] } }));
  await page.goto("/admin/pickup-queue?store=7");
  await expect(page.getByRole("alert")).toHaveText("Không tải được hàng chờ");
  await page.getByRole("button", { name: "Thử lại" }).click();
  await expect(page.getByText("Hôm nay không có việc nhận hàng đang chờ.")).toBeVisible();
  expect(attempts).toBe(2);
});
